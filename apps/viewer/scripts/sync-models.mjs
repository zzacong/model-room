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

const APP_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const WORKSPACE = path.resolve(APP_DIR, "..", "..");
const PUBLIC_DIR = path.join(APP_DIR, "public");
const PUBLIC_MODELS = path.join(PUBLIC_DIR, "models");
const STAGING_MODELS = path.join(PUBLIC_DIR, ".models-staging");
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
]);
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const HEX = /^#[0-9a-f]{6}$/i;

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

    models.push({
      slug,
      ...manifest,
      bytes: modelBuffer.byteLength,
      assetUrl: `/models/${modelName}`,
      thumbnailUrl: `/models/${thumbnailName}`,
    });
    uploads.push({ modelName, thumbnailName, modelBuffer, thumbnailBuffer });
  }

  const generated = `// Generated by scripts/sync-models.mjs. Do not edit.
import type { ModelEntry } from '../lib/catalog'

export const models: ModelEntry[] = ${JSON.stringify(models, null, 2)}

export const modelsBySlug = new Map(models.map((model) => [model.slug, model]))
`;

  // Validation is complete. Stage every file first, then swap directories so a
  // failed manifest or read never leaves the published catalog half-missing.
  await mkdir(PUBLIC_DIR, { recursive: true });
  await mkdir(path.dirname(GENERATED_CATALOG), { recursive: true });
  await rm(STAGING_MODELS, { recursive: true, force: true });
  await mkdir(STAGING_MODELS, { recursive: true });
  const stagingCatalog = `${GENERATED_CATALOG}.tmp`;

  try {
    for (const upload of uploads) {
      await Promise.all([
        writeFile(path.join(STAGING_MODELS, upload.modelName), upload.modelBuffer),
        writeFile(path.join(STAGING_MODELS, upload.thumbnailName), upload.thumbnailBuffer),
      ]);
    }
    await writeFile(stagingCatalog, generated, "utf8");
    await rm(PUBLIC_MODELS, { recursive: true, force: true });
    await rename(STAGING_MODELS, PUBLIC_MODELS);
    await rename(stagingCatalog, GENERATED_CATALOG);
  } catch (error) {
    await rm(STAGING_MODELS, { recursive: true, force: true });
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
