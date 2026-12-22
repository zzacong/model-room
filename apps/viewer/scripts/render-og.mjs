import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import opentype from "opentype.js";
import sharp from "sharp";

const FONTS_DIR = path.join(path.dirname(fileURLToPath(import.meta.url)), "fonts");

function loadFont(filename) {
  const data = readFileSync(path.join(FONTS_DIR, filename));
  return opentype.parse(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength));
}

const displayFont = loadFont("BricolageGrotesque-SemiBold.ttf");
const sansFont = loadFont("InstrumentSans-SemiBold.ttf");

const WIDTH = 1200;
const HEIGHT = 630;
const MARGIN = 72;
const INK = "#07090d";
const JPEG = { quality: 86, mozjpeg: true };

function textPath(font, text, x, baseline, size, tracking = 0) {
  if (tracking === 0) {
    return {
      d: font.getPath(text, x, baseline, size).toPathData(1),
      width: font.getAdvanceWidth(text, size),
    };
  }
  let cursor = x;
  let d = "";
  for (const char of Array.from(text)) {
    d += font.getPath(char, cursor, baseline, size).toPathData(1);
    cursor += font.getAdvanceWidth(char, size) + tracking;
  }
  return { d, width: cursor - x - tracking };
}

function fitTitle(font, text, { maxWidth, maxLines, startSize, minSize }) {
  for (let size = startSize; size >= minSize; size -= 2) {
    const lines = [];
    let current = "";
    let overflow = false;
    for (const word of text.split(/\s+/)) {
      const candidate = current ? `${current} ${word}` : word;
      if (font.getAdvanceWidth(candidate, size) <= maxWidth) {
        current = candidate;
        continue;
      }
      if (current) lines.push(current);
      current = word;
      if (font.getAdvanceWidth(word, size) > maxWidth) {
        overflow = true;
        break;
      }
    }
    if (current) lines.push(current);
    if (!overflow && lines.length <= maxLines) return { size, lines };
  }
  return { size: minSize, lines: [text] };
}

function roomMark(x, y, color) {
  return `<g transform="translate(${x} ${y}) scale(1.25)" fill="none" stroke="${color}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="M12 2.6 21 7.5v9L12 21.4 3 16.5v-9L12 2.6Z"/><path d="M3 7.5 12 12.3l9-4.8M12 12.3v9.1"/></g>`;
}

function brand(x, y, label) {
  const text = textPath(sansFont, label, x + 42, y + 23, 19, 3.2);
  return `${roomMark(x, y, "#ffffff")}<path d="${text.d}" fill="#ffffff"/>`;
}

function accentBar(x, y, color) {
  return `<rect x="${x}" y="${y}" width="56" height="6" rx="3" fill="${color}"/>`;
}

function titleLines(title, x, firstBaseline, lineHeight, fill = "#ffffff") {
  return title.lines
    .map(
      (line, index) =>
        `<path d="${displayFont.getPath(line, x, firstBaseline + index * lineHeight, title.size).toPathData(1)}" fill="${fill}"/>`,
    )
    .join("");
}

function svg(body) {
  return Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${HEIGHT}" viewBox="0 0 ${WIDTH} ${HEIGHT}">${body}</svg>`,
  );
}

function wideScrims() {
  return `<defs>
    <linearGradient id="bottom" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0.34" stop-color="${INK}" stop-opacity="0"/>
      <stop offset="0.68" stop-color="${INK}" stop-opacity="0.58"/>
      <stop offset="1" stop-color="${INK}" stop-opacity="0.94"/>
    </linearGradient>
    <linearGradient id="top" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${INK}" stop-opacity="0.62"/>
      <stop offset="1" stop-color="${INK}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect width="${WIDTH}" height="${HEIGHT}" fill="url(#bottom)"/>
  <rect width="${WIDTH}" height="240" fill="url(#top)"/>`;
}

function bottomTitleBlock(
  title,
  x,
  maxWidth,
  color,
  { lastBaseline, maxLines, startSize, minSize },
) {
  const fitted = fitTitle(displayFont, title, { maxWidth, maxLines, startSize, minSize });
  const lineHeight = Math.round(fitted.size * 1.02);
  const firstBaseline = lastBaseline - (fitted.lines.length - 1) * lineHeight;
  const accentY = Math.round(firstBaseline - fitted.size * 0.84 - 22);
  return `${accentBar(x, accentY, color)}${titleLines(fitted, x, firstBaseline, lineHeight)}`;
}

export async function renderModelOg({ thumbnail, title, accent, shape }) {
  if (shape === "tall") {
    const size = 504;
    const blurred = await sharp(thumbnail)
      .resize(WIDTH, HEIGHT, { fit: "cover" })
      .blur(44)
      .modulate({ brightness: 0.55, saturation: 0.9 })
      .toBuffer();
    const portrait = await sharp(thumbnail)
      .resize(size, HEIGHT, { fit: "cover", position: "centre" })
      .toBuffer();
    const overlay = svg(`
      <defs>
        <linearGradient id="left" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stop-color="${INK}" stop-opacity="0.97"/>
          <stop offset="0.5" stop-color="${INK}" stop-opacity="0.9"/>
          <stop offset="0.76" stop-color="${INK}" stop-opacity="0.3"/>
          <stop offset="1" stop-color="${INK}" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <rect width="${WIDTH}" height="${HEIGHT}" fill="url(#left)"/>
      ${brand(MARGIN, 56, "MODEL ROOM")}
      ${bottomTitleBlock(title, MARGIN, 540, accent, {
        lastBaseline: HEIGHT - 72,
        maxLines: 2,
        startSize: 72,
        minSize: 42,
      })}`);
    return sharp(blurred)
      .composite([
        { input: portrait, left: WIDTH - size, top: 0 },
        { input: overlay, left: 0, top: 0 },
      ])
      .jpeg(JPEG)
      .toBuffer();
  }

  const base = await sharp(thumbnail)
    .resize(WIDTH, HEIGHT, { fit: "cover", position: "centre" })
    .toBuffer();
  const overlay = svg(`
    ${wideScrims()}
    ${brand(MARGIN, 56, "MODEL ROOM")}
    ${bottomTitleBlock(title, MARGIN, 940, accent, {
      lastBaseline: HEIGHT - 72,
      maxLines: 2,
      startSize: 78,
      minSize: 46,
    })}`);
  return sharp(base)
    .composite([{ input: overlay, left: 0, top: 0 }])
    .jpeg(JPEG)
    .toBuffer();
}

export async function renderHomeOg({ thumbnail, count }) {
  const base = await sharp(thumbnail)
    .resize(WIDTH, HEIGHT, { fit: "cover", position: "centre" })
    .toBuffer();
  const fitted = { size: 78, lines: ["Small worlds,", "built from scratch."] };
  const lineHeight = Math.round(fitted.size * 1.02);
  const subtitleBaseline = HEIGHT - 62;
  const lastBaseline = subtitleBaseline - 52;
  const firstBaseline = lastBaseline - (fitted.lines.length - 1) * lineHeight;
  const accentY = Math.round(firstBaseline - fitted.size * 0.84 - 22);
  const subtitle = textPath(
    sansFont,
    `${count} procedural 3D scenes, built from code.`,
    MARGIN,
    subtitleBaseline,
    26,
  );
  const overlay = svg(`
    <defs>
      <linearGradient id="left" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="${INK}" stop-opacity="0.92"/>
        <stop offset="0.48" stop-color="${INK}" stop-opacity="0.72"/>
        <stop offset="1" stop-color="${INK}" stop-opacity="0"/>
      </linearGradient>
      <linearGradient id="bottom" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0.3" stop-color="${INK}" stop-opacity="0"/>
        <stop offset="1" stop-color="${INK}" stop-opacity="0.86"/>
      </linearGradient>
    </defs>
    <rect width="${WIDTH}" height="${HEIGHT}" fill="url(#left)"/>
    <rect width="${WIDTH}" height="${HEIGHT}" fill="url(#bottom)"/>
    ${brand(MARGIN, 56, "MODEL ROOM")}
    ${accentBar(MARGIN, accentY, "#1e37ff")}
    ${titleLines(fitted, MARGIN, firstBaseline, lineHeight)}
    <path d="${subtitle.d}" fill="#ffffff" fill-opacity="0.84"/>`);
  return sharp(base)
    .composite([{ input: overlay, left: 0, top: 0 }])
    .jpeg(JPEG)
    .toBuffer();
}
