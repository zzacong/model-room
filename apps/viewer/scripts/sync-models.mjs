#!/usr/bin/env node
/**
 * Build the gallery catalog from top-level project folders.
 *
 * gallery.json is the single source of truth for display order: every project
 * whose root contains model.json must be listed there exactly once, alongside
 * its model.glb and thumbnail.webp. Everything else is ignored, so viewer builds
 * and experiments can never leak into the catalog.
 */
import { createHash } from "node:crypto";
import { mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { renderHomeOg, renderModelOg } from "./render-og.mjs";

const APP_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WORKSPACE = path.resolve(APP_DIR, "..", "..");
const PUBLIC_DIR = path.join(APP_DIR, "public");
const PUBLIC_MODELS = path.join(PUBLIC_DIR, "models");
const PUBLIC_OG = path.join(PUBLIC_DIR, "og");
const STAGING_MODELS = path.join(PUBLIC_DIR, ".models-staging");
const STAGING_OG = path.join(PUBLIC_DIR, ".og-staging");
const GENERATED_CATALOG = path.join(APP_DIR, "src", "generated", "catalog.ts");
const GALLERY_INDEX = path.join(APP_DIR, "gallery.json");

const SHAPES = new Set(["wide", "tall"]);
const VIEWS = new Set(["hero", "front", "side", "top"]);
const VIEWER_KEYS = new Set([
  "defaultView",
  "exposure",
  "bloom",
  "bloomThreshold",
  "environmentIntensity",
  "heroDirection",
  "hideNodes",
  "rig",
]);
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const HEX = /^#[0-9a-f]{6}$/i;
const RIG_KEYS = new Set([
  "defaultOn",
  "toneMapping",
  "exposure",
  "bloom",
  "bloomThreshold",
  "saturation",
  "environmentIntensity",
  "ambient",
  "backdrop",
  "lights",
]);
const RIG_TONE_MAPPINGS = new Set(["linear", "neutral", "aces", "agx"]);

function fail(where, message) {
  throw new Error(`${where}: ${message}`);
}

function assertString(where, value) {
  if (typeof value !== "string" || value.trim() === "") {
    fail(where, "must be a non-empty string");
  }
  return value.trim();
}

function assertFinite(where, value, min, max) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max) {
    fail(where, `must be a number between ${min} and ${max}`);
  }
  return value;
}

function assertHex(where, value) {
  if (typeof value !== "string" || !HEX.test(value)) {
    fail(where, "must be a six-digit hex colour");
  }
  return value.toLowerCase();
}

function assertObject(where, value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    fail(where, "must be an object");
  }
  return value;
}

function assertAllowedKeys(where, value, allowed) {
  for (const key of Object.keys(value)) {
    if (!allowed.has(key)) fail(`${where}.${key}`, "is not a supported setting");
  }
}

function assertVec3(where, value, { min = -Infinity, max = Infinity, nonzero = false } = {}) {
  if (
    !Array.isArray(value) ||
    value.length !== 3 ||
    value.some(
      (item) => typeof item !== "number" || !Number.isFinite(item) || item < min || item > max,
    ) ||
    (nonzero && value.every((item) => item === 0))
  ) {
    const bounds = Number.isFinite(min) && Number.isFinite(max) ? ` between ${min} and ${max}` : "";
    const nonZero = nonzero ? " and non-zero" : "";
    fail(where, `must be a [x, y, z] array${bounds}${nonZero}`);
  }
  return [...value];
}

const LIGHT_KEYS = {
  directional: new Set(["type", "color", "intensity", "direction", "castShadow"]),
  point: new Set(["type", "color", "intensity", "position", "distance", "decay"]),
  spot: new Set([
    "type",
    "color",
    "intensity",
    "position",
    "direction",
    "angle",
    "penumbra",
    "distance",
    "decay",
    "castShadow",
  ]),
};

function cleanRigLight(where, raw) {
  const light = assertObject(where, raw);
  if (typeof raw.type !== "string" || !Object.hasOwn(LIGHT_KEYS, raw.type)) {
    fail(`${where}.type`, 'must be "directional", "point" or "spot"');
  }
  assertAllowedKeys(where, light, LIGHT_KEYS[raw.type]);
  const clean = {
    type: raw.type,
    color: assertHex(`${where}.color`, raw.color),
    intensity: assertFinite(`${where}.intensity`, raw.intensity, 0, 10000),
  };
  if (raw.type === "directional") {
    clean.direction = assertVec3(`${where}.direction`, raw.direction, { nonzero: true });
    if (raw.castShadow !== undefined) {
      if (typeof raw.castShadow !== "boolean") {
        fail(`${where}.castShadow`, "must be a boolean");
      }
      clean.castShadow = raw.castShadow;
    }
    return clean;
  }
  clean.position = assertVec3(`${where}.position`, raw.position, { min: -1000, max: 1000 });
  if (raw.distance !== undefined) {
    clean.distance = assertFinite(`${where}.distance`, raw.distance, 0, 100);
  }
  if (raw.decay !== undefined) {
    clean.decay = assertFinite(`${where}.decay`, raw.decay, 0, 4);
  }
  if (raw.type === "spot") {
    clean.direction = assertVec3(`${where}.direction`, raw.direction, { nonzero: true });
    clean.angle = assertFinite(`${where}.angle`, raw.angle, 1, 179);
    if (raw.penumbra !== undefined) {
      clean.penumbra = assertFinite(`${where}.penumbra`, raw.penumbra, 0, 1);
    }
    if (raw.castShadow !== undefined) {
      if (typeof raw.castShadow !== "boolean") {
        fail(`${where}.castShadow`, "must be a boolean");
      }
      clean.castShadow = raw.castShadow;
    }
  }
  return clean;
}

function cleanRigBackdrop(where, raw) {
  const backdrop = assertObject(where, raw);
  assertAllowedKeys(where, backdrop, new Set(["stops", "glow", "vignette"]));
  if (!Array.isArray(backdrop.stops) || backdrop.stops.length < 2 || backdrop.stops.length > 12) {
    fail(`${where}.stops`, "must contain between 2 and 12 colour stops");
  }
  let previous = -Infinity;
  const stops = backdrop.stops.map((item, index) => {
    const stopWhere = `${where}.stops[${index}]`;
    const stop = assertObject(stopWhere, item);
    assertAllowedKeys(stopWhere, stop, new Set(["at", "color"]));
    const at = assertFinite(`${stopWhere}.at`, stop.at, 0, 1);
    if (at <= previous) fail(`${stopWhere}.at`, "must increase from stop to stop");
    previous = at;
    return { at, color: assertHex(`${stopWhere}.color`, stop.color) };
  });

  const clean = { stops };
  if (backdrop.glow !== undefined) {
    const glowWhere = `${where}.glow`;
    const glow = assertObject(glowWhere, backdrop.glow);
    assertAllowedKeys(glowWhere, glow, new Set(["color", "opacity", "center", "radius"]));
    const cleanGlow = { color: assertHex(`${glowWhere}.color`, glow.color) };
    if (glow.opacity !== undefined) {
      cleanGlow.opacity = assertFinite(`${glowWhere}.opacity`, glow.opacity, 0, 1);
    }
    if (glow.center !== undefined) {
      if (
        !Array.isArray(glow.center) ||
        glow.center.length !== 2 ||
        glow.center.some(
          (item) => typeof item !== "number" || !Number.isFinite(item) || item < -1 || item > 2,
        )
      ) {
        fail(`${glowWhere}.center`, "must be a [x, y] pair between -1 and 2");
      }
      cleanGlow.center = [...glow.center];
    }
    if (glow.radius !== undefined) {
      cleanGlow.radius = assertFinite(`${glowWhere}.radius`, glow.radius, 0.02, 2);
    }
    clean.glow = cleanGlow;
  }
  if (backdrop.vignette !== undefined) {
    clean.vignette = assertFinite(`${where}.vignette`, backdrop.vignette, 0, 1);
  }
  return clean;
}

function cleanRig(where, raw) {
  const rig = assertObject(where, raw);
  assertAllowedKeys(where, rig, RIG_KEYS);
  const clean = {};
  if (rig.defaultOn !== undefined) {
    if (typeof rig.defaultOn !== "boolean") fail(`${where}.defaultOn`, "must be a boolean");
    clean.defaultOn = rig.defaultOn;
  }
  if (rig.toneMapping !== undefined) {
    if (!RIG_TONE_MAPPINGS.has(rig.toneMapping)) {
      fail(`${where}.toneMapping`, 'must be "linear", "neutral", "aces" or "agx"');
    }
    clean.toneMapping = rig.toneMapping;
  }
  if (rig.exposure !== undefined) {
    clean.exposure = assertFinite(`${where}.exposure`, rig.exposure, 0.25, 3);
  }
  if (rig.bloom !== undefined) {
    clean.bloom = assertFinite(`${where}.bloom`, rig.bloom, 0, 2);
  }
  if (rig.bloomThreshold !== undefined) {
    clean.bloomThreshold = assertFinite(`${where}.bloomThreshold`, rig.bloomThreshold, 0, 2);
  }
  if (rig.saturation !== undefined) {
    clean.saturation = assertFinite(`${where}.saturation`, rig.saturation, -1, 1);
  }
  if (rig.environmentIntensity !== undefined) {
    clean.environmentIntensity = assertFinite(
      `${where}.environmentIntensity`,
      rig.environmentIntensity,
      0,
      3,
    );
  }
  if (rig.ambient !== undefined) {
    const ambientWhere = `${where}.ambient`;
    const ambient = assertObject(ambientWhere, rig.ambient);
    assertAllowedKeys(ambientWhere, ambient, new Set(["color", "intensity"]));
    clean.ambient = {
      color: assertHex(`${ambientWhere}.color`, ambient.color),
      intensity: assertFinite(`${ambientWhere}.intensity`, ambient.intensity, 0, 5),
    };
  }
  if (rig.backdrop !== undefined) {
    clean.backdrop = cleanRigBackdrop(`${where}.backdrop`, rig.backdrop);
  }
  if (rig.lights !== undefined) {
    if (!Array.isArray(rig.lights) || rig.lights.length > 16) {
      fail(`${where}.lights`, "must be an array of at most 16 lights");
    }
    clean.lights = rig.lights.map((light, index) =>
      cleanRigLight(`${where}.lights[${index}]`, light),
    );
  }
  return clean;
}

function validateManifest(slug, raw) {
  const where = `${slug}/model.json`;
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    fail(where, "must contain a JSON object");
  }
  const title = assertString(`${where} title`, raw.title);
  const description = assertString(`${where} description`, raw.description);
  if (!Array.isArray(raw.tags) || raw.tags.length === 0) {
    fail(where, "tags must be a non-empty array");
  }
  const tags = raw.tags.map((tag, index) => assertString(`${where} tags[${index}]`, tag));
  if (!SHAPES.has(raw.shape)) fail(where, `shape must be "wide" or "tall"`);
  if (typeof raw.accent !== "string" || !HEX.test(raw.accent)) {
    fail(where, "accent must be a six-digit hex colour");
  }

  const viewer = raw.viewer === undefined ? {} : raw.viewer;
  if (viewer === null || typeof viewer !== "object" || Array.isArray(viewer)) {
    fail(where, "viewer must be an object");
  }
  for (const key of Object.keys(viewer)) {
    if (!VIEWER_KEYS.has(key)) fail(`${where} viewer.${key}`, "is not a supported viewer setting");
  }
  const cleanViewer = {};
  if (viewer.defaultView !== undefined) {
    if (!VIEWS.has(viewer.defaultView))
      fail(`${where} viewer.defaultView`, "is not a known camera view");
    cleanViewer.defaultView = viewer.defaultView;
  }
  if (viewer.exposure !== undefined) {
    cleanViewer.exposure = assertFinite(`${where} viewer.exposure`, viewer.exposure, 0.25, 3);
  }
  if (viewer.bloom !== undefined) {
    cleanViewer.bloom = assertFinite(`${where} viewer.bloom`, viewer.bloom, 0, 2);
  }
  if (viewer.bloomThreshold !== undefined) {
    cleanViewer.bloomThreshold = assertFinite(
      `${where} viewer.bloomThreshold`,
      viewer.bloomThreshold,
      0,
      2,
    );
  }
  if (viewer.environmentIntensity !== undefined) {
    cleanViewer.environmentIntensity = assertFinite(
      `${where} viewer.environmentIntensity`,
      viewer.environmentIntensity,
      0,
      3,
    );
  }
  if (viewer.heroDirection !== undefined) {
    if (
      !Array.isArray(viewer.heroDirection) ||
      viewer.heroDirection.length !== 3 ||
      viewer.heroDirection.some(
        (value) => typeof value !== "number" || !Number.isFinite(value) || Math.abs(value) > 10,
      ) ||
      viewer.heroDirection.every((value) => value === 0)
    ) {
      fail(`${where} viewer.heroDirection`, "must be a non-zero [x, y, z] direction");
    }
    cleanViewer.heroDirection = [...viewer.heroDirection];
  }
  if (viewer.hideNodes !== undefined) {
    if (!Array.isArray(viewer.hideNodes)) {
      fail(`${where} viewer.hideNodes`, "must be an array of node-name prefixes");
    }
    cleanViewer.hideNodes = viewer.hideNodes.map((prefix, index) =>
      assertString(`${where} viewer.hideNodes[${index}]`, prefix),
    );
  }
  if (viewer.rig !== undefined) {
    cleanViewer.rig = cleanRig(`${where} viewer.rig`, viewer.rig);
  }

  return {
    title,
    description,
    tags,
    shape: raw.shape,
    accent: raw.accent.toLowerCase(),
    viewer: cleanViewer,
  };
}

function hashOf(buffer) {
  return createHash("sha256").update(buffer).digest("hex").slice(0, 10);
}

async function loadGalleryIndex() {
  const raw = await readFile(GALLERY_INDEX, "utf8").catch(() => fail("gallery.json", "is missing"));
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    fail("gallery.json", `invalid JSON (${error.message})`);
  }
  if (!Array.isArray(parsed)) fail("gallery.json", "must contain an array of project slugs");

  const seen = new Set();
  return parsed.map((value, index) => {
    const where = `gallery.json [${index}]`;
    const slug = assertString(where, value);
    if (!SLUG.test(slug)) fail(where, "must be a lowercase kebab-case project slug");
    if (seen.has(slug)) fail(where, `duplicate slug "${slug}"`);
    seen.add(slug);
    return slug;
  });
}

async function main() {
  const galleryOrder = await loadGalleryIndex();
  const entries = await readdir(WORKSPACE, { withFileTypes: true });
  const projects = new Map();
  const skipped = [];

  for (const entry of entries) {
    if (!entry.isDirectory() || entry.name.startsWith(".") || entry.name === "apps") continue;
    const slug = entry.name;
    const projectDir = path.join(WORKSPACE, slug);
    const manifestPath = path.join(projectDir, "model.json");
    let rawManifest;
    try {
      rawManifest = await readFile(manifestPath, "utf8");
    } catch (error) {
      if (error && error.code === "ENOENT") {
        skipped.push(slug);
        continue;
      }
      throw error;
    }

    if (!SLUG.test(slug)) fail(slug, "folder name must be lowercase kebab-case");

    let parsed;
    try {
      parsed = JSON.parse(rawManifest);
    } catch (error) {
      fail(`${slug}/model.json`, `invalid JSON (${error.message})`);
    }
    projects.set(slug, { projectDir, manifest: validateManifest(slug, parsed) });
  }

  for (const slug of galleryOrder) {
    if (!projects.has(slug)) {
      fail("gallery.json", `"${slug}" does not match a top-level project with model.json`);
    }
  }
  const indexed = new Set(galleryOrder);
  for (const slug of [...projects.keys()].sort()) {
    if (!indexed.has(slug)) fail("gallery.json", `"${slug}" has model.json but is not listed`);
  }

  const models = [];
  const uploads = [];
  let homeThumbnail = null;

  for (const slug of galleryOrder) {
    const { projectDir, manifest } = projects.get(slug);
    const modelPath = path.join(projectDir, "model.glb");
    const thumbnailPath = path.join(projectDir, "thumbnail.webp");
    const [modelBuffer, thumbnailBuffer] = await Promise.all([
      readFile(modelPath).catch(() => fail(slug, "model.glb is missing")),
      readFile(thumbnailPath).catch(() => fail(slug, "thumbnail.webp is missing")),
    ]);

    if (modelBuffer.subarray(0, 4).toString("ascii") !== "glTF") {
      fail(`${slug}/model.glb`, "is not a binary glTF file");
    }
    if (
      thumbnailBuffer.subarray(0, 4).toString("ascii") !== "RIFF" ||
      thumbnailBuffer.subarray(8, 12).toString("ascii") !== "WEBP"
    ) {
      fail(`${slug}/thumbnail.webp`, "is not a WebP image");
    }

    const modelHash = hashOf(modelBuffer);
    const thumbnailHash = hashOf(thumbnailBuffer);
    const modelName = `${slug}.${modelHash}.glb`;
    const thumbnailName = `${slug}.${thumbnailHash}.webp`;
    const ogBuffer = await renderModelOg({
      thumbnail: thumbnailBuffer,
      title: manifest.title,
      accent: manifest.accent,
      shape: manifest.shape,
    });
    const ogName = `${slug}.${hashOf(ogBuffer)}.jpg`;
    if (!homeThumbnail && manifest.shape === "wide") homeThumbnail = thumbnailBuffer;

    models.push({
      slug,
      ...manifest,
      bytes: modelBuffer.byteLength,
      assetUrl: `/models/${modelName}`,
      thumbnailUrl: `/models/${thumbnailName}`,
      ogImageUrl: `/og/${ogName}`,
    });
    uploads.push({ modelName, thumbnailName, ogName, modelBuffer, thumbnailBuffer, ogBuffer });
  }

  const homeOgBuffer = await renderHomeOg({
    thumbnail: homeThumbnail ?? uploads[0].thumbnailBuffer,
    count: models.length,
  });
  const homeOgImageUrl = `/og/home.${hashOf(homeOgBuffer)}.jpg`;

  const generated = `// Generated by scripts/sync-models.mjs. Do not edit.
import type { ModelEntry } from '../lib/catalog'

export const models: ModelEntry[] = ${JSON.stringify(models, null, 2)}

export const modelsBySlug = new Map(models.map((model) => [model.slug, model]))

export const homeOgImageUrl = ${JSON.stringify(homeOgImageUrl)}
`;

  // Validation is complete. Stage every file first, then swap directories so a
  // failed manifest or read never leaves the published catalog half-missing.
  await mkdir(PUBLIC_DIR, { recursive: true });
  await mkdir(path.dirname(GENERATED_CATALOG), { recursive: true });
  await rm(STAGING_MODELS, { recursive: true, force: true });
  await rm(STAGING_OG, { recursive: true, force: true });
  await mkdir(STAGING_MODELS, { recursive: true });
  await mkdir(STAGING_OG, { recursive: true });
  const stagingCatalog = `${GENERATED_CATALOG}.tmp`;

  try {
    await writeFile(path.join(STAGING_OG, path.basename(homeOgImageUrl)), homeOgBuffer);
    for (const upload of uploads) {
      await Promise.all([
        writeFile(path.join(STAGING_MODELS, upload.modelName), upload.modelBuffer),
        writeFile(path.join(STAGING_MODELS, upload.thumbnailName), upload.thumbnailBuffer),
        writeFile(path.join(STAGING_OG, upload.ogName), upload.ogBuffer),
      ]);
    }
    await writeFile(stagingCatalog, generated, "utf8");
    await rm(PUBLIC_MODELS, { recursive: true, force: true });
    await rename(STAGING_MODELS, PUBLIC_MODELS);
    await rm(PUBLIC_OG, { recursive: true, force: true });
    await rename(STAGING_OG, PUBLIC_OG);
    await rename(stagingCatalog, GENERATED_CATALOG);
  } catch (error) {
    await rm(STAGING_MODELS, { recursive: true, force: true });
    await rm(STAGING_OG, { recursive: true, force: true });
    await rm(stagingCatalog, { force: true });
    throw error;
  }

  for (const model of models) {
    console.log(
      `  ${model.slug.padEnd(30)} ${(model.bytes / 1e6).toFixed(1).padStart(5)} MB  ${model.assetUrl}`,
    );
  }
  for (const slug of skipped.sort()) console.log(`  ${slug}: no model.json, skipped`);
  console.log(`Catalogued ${models.length} models.`);
}

main().catch((error) => {
  console.error(`\nModel sync failed: ${error.message}`);
  process.exit(1);
});
