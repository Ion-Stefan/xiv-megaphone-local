#!/usr/bin/env node
// Draws the app's logo and writes every icon file made from it:
//
//   art-assets/logo.svg            the logo (sidebar)
//   art-assets/logo-256.png        the same as a picture (window icon, README)
//   resources/app.ico              the program's icon
//   resources/connected.ico        tray icon while the game is connected
//   resources/disconnected.ico     tray icon while it is not (grey, no sound waves)
//
// The drawing is the `logo()` function below: change it and run
//
//   CHROME=/path/to/chrome node scripts/make-icons.mjs
//
// A Chrome or Chromium is needed to turn the drawing into pixels (it is looked for
// under the usual names when CHROME is not set). Nothing else is installed.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { crc32, deflateSync, inflateSync } from "node:zlib";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

/**
 * The logo: a megaphone on a dark tile, in the gold of the app's theme.
 * `on` adds the sound waves and the colour; `small` is a bolder cut for 16 to 24 pixels.
 */
function logo({ on = true, small = false, id = "logo" } = {}) {
  const tile = small
    ? '<rect x="4" y="4" width="248" height="248" rx="60" fill="url(#ID-tile)"/>'
    : '<rect x="8" y="8" width="240" height="240" rx="56" fill="url(#ID-tile)"/>' +
      '<rect x="9" y="9" width="238" height="238" rx="55" fill="none" stroke="#fff" stroke-opacity=".09" stroke-width="2"/>';
  const waves = !on
    ? ""
    : small
      ? '<path d="M178 84 A56 56 0 0 1 178 172" fill="none" stroke-width="20"/>'
      : '<path d="M172 104 A34 34 0 0 1 172 152" fill="none" stroke-width="12"/>' +
        '<path d="M190 80 A62 62 0 0 1 190 176" fill="none" stroke-width="12"/>';
  // Without its waves the megaphone sits a little further right, so it does not look cut off.
  const centre = small ? (on ? 126 : 110) : on ? 132 : 114;
  const place = `translate(128 128) ${small ? "scale(1.16) " : ""}rotate(-12) translate(-${centre} -131)`;
  const [light, dark] = on ? ["#f6d27a", "#d9982c"] : ["#a3acba", "#6f7887"];
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <title>XIV Megaphone</title>
  <defs>
    <linearGradient id="ID-tile" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#262b37"/>
      <stop offset="1" stop-color="#0e1014"/>
    </linearGradient>
    <linearGradient id="ID-ink" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="${light}"/>
      <stop offset="1" stop-color="${dark}"/>
    </linearGradient>
  </defs>
  ${tile}
  <g transform="${place}" fill="url(#ID-ink)" stroke="url(#ID-ink)" stroke-linejoin="round" stroke-linecap="round">
    <path d="M74 110 L146 74 V182 L74 146 Z" stroke-width="${small ? 16 : 12}"/>
    <rect x="46" y="105" width="30" height="46" rx="10" stroke="none"/>
    <path d="M94 160 L102 192" fill="none" stroke-width="${small ? 20 : 16}"/>
    ${waves}
  </g>
</svg>
`.replaceAll("ID-", `${id}-`);
}

// ---------------------------------------------------------------- what to draw
const SMALL_UP_TO = 24;
const wanted = [
  { file: "app", on: true, sizes: [16, 24, 32, 48, 64, 256] },
  { file: "connected", on: true, sizes: [16, 20, 24, 32, 48] },
  { file: "disconnected", on: false, sizes: [16, 20, 24, 32, 48] },
];
const tiles = new Map(); // "on:size" -> { on, size, x, y }
let x = 0;
for (const { on, sizes } of wanted) {
  for (const size of sizes) {
    const key = `${on}:${size}`;
    if (tiles.has(key)) continue;
    tiles.set(key, { on, size, x, y: 0 });
    x += size + 8;
  }
}
const sheet = { width: x, height: 256 };

// ---------------------------------------------------------------- render with Chrome
function findChrome() {
  if (process.env.CHROME) return process.env.CHROME;
  for (const name of [
    "google-chrome-stable",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "chrome",
  ]) {
    try {
      execFileSync(name, ["--version"], { stdio: "ignore" });
      return name;
    } catch {}
  }
  throw new Error("No Chrome or Chromium found. Set CHROME to its path.");
}

function render() {
  const html = `<!doctype html><html><body style="margin:0;background:transparent">${[
    ...tiles.entries(),
  ]
    .map(([key, t]) =>
      logo({ on: t.on, small: t.size <= SMALL_UP_TO, id: `i${key.replace(":", "")}` }).replace(
        "<svg ",
        `<svg width="${t.size}" height="${t.size}" style="position:absolute;left:${t.x}px;top:${t.y}px" `,
      ),
    )
    .join("")}</body></html>`;
  const work = mkdtempSync(join(tmpdir(), "megaphone-icons-"));
  try {
    const out = join(work, "sheet.png");
    execFileSync(
      findChrome(),
      [
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--force-device-scale-factor=1",
        "--default-background-color=00000000",
        `--user-data-dir=${join(work, "profile")}`,
        `--window-size=${sheet.width},${sheet.height}`,
        `--screenshot=${out}`,
        `data:text/html;base64,${Buffer.from(html).toString("base64")}`,
      ],
      { stdio: "ignore", timeout: 120_000 },
    );
    return decodePng(readFileSync(out));
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

// ---------------------------------------------------------------- PNG and ICO
/** Reads an 8-bit RGB or RGBA PNG (what Chrome writes) into RGBA pixels. */
function decodePng(file) {
  let at = 8;
  let width = 0;
  let height = 0;
  let channels = 4;
  const data = [];
  while (at < file.length) {
    const length = file.readUInt32BE(at);
    const type = file.toString("latin1", at + 4, at + 8);
    const body = file.subarray(at + 8, at + 8 + length);
    if (type === "IHDR") {
      width = body.readUInt32BE(0);
      height = body.readUInt32BE(4);
      const [depth, colour, , , interlace] = body.subarray(8);
      if (depth !== 8 || (colour !== 6 && colour !== 2) || interlace !== 0) {
        throw new Error(`unexpected PNG format (depth ${depth}, colour type ${colour})`);
      }
      channels = colour === 6 ? 4 : 3;
    } else if (type === "IDAT") {
      data.push(body);
    }
    at += length + 12;
  }
  const raw = inflateSync(Buffer.concat(data));
  const stride = width * channels;
  const rows = Buffer.alloc(stride * height);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)];
    for (let i = 0; i < stride; i++) {
      const value = raw[y * (stride + 1) + 1 + i];
      const left = i >= channels ? rows[y * stride + i - channels] : 0;
      const up = y > 0 ? rows[(y - 1) * stride + i] : 0;
      const corner = y > 0 && i >= channels ? rows[(y - 1) * stride + i - channels] : 0;
      let predicted = 0;
      if (filter === 1) predicted = left;
      else if (filter === 2) predicted = up;
      else if (filter === 3) predicted = (left + up) >> 1;
      else if (filter === 4) {
        const p = left + up - corner;
        const [a, b, c] = [Math.abs(p - left), Math.abs(p - up), Math.abs(p - corner)];
        predicted = a <= b && a <= c ? left : b <= c ? up : corner;
      }
      rows[y * stride + i] = (value + predicted) & 255;
    }
  }
  const rgba = Buffer.alloc(width * height * 4, 255);
  for (let i = 0; i < width * height; i++) rows.copy(rgba, i * 4, i * channels, (i + 1) * channels);
  return { width, height, rgba };
}

function crop(image, x0, y0, size) {
  const rgba = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y++) {
    const from = ((y0 + y) * image.width + x0) * 4;
    image.rgba.copy(rgba, y * size * 4, from, from + size * 4);
  }
  return { width: size, height: size, rgba };
}

function encodePng({ width, height, rgba }) {
  const chunk = (type, body) => {
    const head = Buffer.alloc(8);
    head.writeUInt32BE(body.length, 0);
    head.write(type, 4, "latin1");
    const sum = Buffer.alloc(4);
    sum.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), body])), 0);
    return Buffer.concat([head, body, sum]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 6, 0, 0, 0], 8);
  const rows = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y++)
    rgba.copy(rows, y * (width * 4 + 1) + 1, y * width * 4, (y + 1) * width * 4);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(rows, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/** One picture of an .ico file: a PNG at 256 pixels, a plain bitmap below that. */
function icoImage(image) {
  const { width: size, rgba } = image;
  if (size >= 256) return encodePng(image);
  const maskStride = Math.ceil(size / 32) * 4;
  const out = Buffer.alloc(40 + size * size * 4 + maskStride * size);
  out.writeUInt32LE(40, 0);
  out.writeInt32LE(size, 4);
  out.writeInt32LE(size * 2, 8); // picture and mask
  out.writeUInt16LE(1, 12);
  out.writeUInt16LE(32, 14);
  out.writeUInt32LE(size * size * 4 + maskStride * size, 20);
  for (let y = 0; y < size; y++) {
    const row = size - 1 - y; // bottom row first
    for (let x = 0; x < size; x++) {
      const from = (row * size + x) * 4;
      const to = 40 + (y * size + x) * 4;
      out[to] = rgba[from + 2];
      out[to + 1] = rgba[from + 1];
      out[to + 2] = rgba[from];
      out[to + 3] = rgba[from + 3];
      if (rgba[from + 3] === 0)
        out[40 + size * size * 4 + y * maskStride + (x >> 3)] |= 128 >> (x & 7);
    }
  }
  return out;
}

function ico(images) {
  const bodies = images.map(icoImage);
  const head = Buffer.alloc(6 + 16 * images.length);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(images.length, 4);
  let offset = head.length;
  images.forEach((image, i) => {
    const entry = 6 + 16 * i;
    head[entry] = image.width >= 256 ? 0 : image.width;
    head[entry + 1] = image.height >= 256 ? 0 : image.height;
    head.writeUInt16LE(1, entry + 4);
    head.writeUInt16LE(32, entry + 6);
    head.writeUInt32LE(bodies[i].length, entry + 8);
    head.writeUInt32LE(offset, entry + 12);
    offset += bodies[i].length;
  });
  return Buffer.concat([head, ...bodies]);
}

// ---------------------------------------------------------------- write the files
const page = render();
const picture = (on, size) => {
  const t = tiles.get(`${on}:${size}`);
  return crop(page, t.x, t.y, size);
};
const empty = [...tiles.values()].filter((t) =>
  crop(page, t.x, t.y, t.size).rgba.every((v) => v === 0),
);
if (empty.length) throw new Error("Chrome drew nothing: is the window too small for the sheet?");

writeFileSync(join(root, "art-assets/logo.svg"), logo());
writeFileSync(join(root, "art-assets/logo-256.png"), encodePng(picture(true, 256)));
for (const { file, on, sizes } of wanted) {
  writeFileSync(join(root, `resources/${file}.ico`), ico(sizes.map((size) => picture(on, size))));
}
console.log(
  `logo.svg, logo-256.png and ${wanted.length} .ico files written (${tiles.size} pictures drawn)`,
);
