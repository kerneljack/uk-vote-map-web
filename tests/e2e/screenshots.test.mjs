// scripts/screenshots.mjs: the argument handling (no browser) and one real run on the built map data (headless Chromium).
// Run: node --test tests/e2e/screenshots.test.mjs   (or scripts/test-all.sh)
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { inflateSync } from "node:zlib";
import { USAGE, parseArgs, takeScreenshots } from "../../scripts/screenshots.mjs";

const ROOT = path.resolve(import.meta.dirname, "../..");
const REAL = { timeout: 300_000, skip: !existsSync(path.join(ROOT, "site", "data", "meta.json")) };

test("the defaults: the built data in site/data, the pictures into docs/screenshots", () => {
  const options = parseArgs([]);

  assert.equal(options.data, path.join(ROOT, "site", "data"));
  assert.equal(options.out, path.join(ROOT, "docs", "screenshots"));
  assert.equal(options.help, false);
});

test("--data and --out name other folders, and --help asks for the usage text", () => {
  const options = parseArgs(["--data", "/tmp/some-data", "--out", "/tmp/some-pictures"]);

  assert.equal(options.data, "/tmp/some-data");
  assert.equal(options.out, "/tmp/some-pictures");
  assert.equal(parseArgs(["--help"]).help, true);
  assert.equal(parseArgs(["-h"]).help, true);
  assert.match(USAGE, /--data/);
  assert.match(USAGE, /--out/);
  assert.match(USAGE, /CHROME_BIN/);
});

test("an unknown option or an option without its folder is an error, not silently ignored", () => {
  assert.throws(() => parseArgs(["--frobnicate"]), /unknown option '--frobnicate'/);
  assert.throws(() => parseArgs(["--data"]), /--data needs a folder/);
  assert.throws(() => parseArgs(["--out", "--data", "x"]), /--out needs a folder/);
});

test("without built map data it stops with a message that says how to build it, and writes nothing", async () => {
  const empty = mkdtempSync(path.join(tmpdir(), "no-data-"));
  const out = path.join(tmpdir(), `never-made-${process.pid}`);
  try {
    await assert.rejects(takeScreenshots({ data: empty, out }), /no map data in .*build\.sh/s);
    assert.equal(existsSync(out), false, "nothing is created when there is nothing to show");
  } finally { rmSync(empty, { recursive: true, force: true }); }
});

function chunkTypes(file) {
  const data = readFileSync(file);
  let position = 8;
  const types = new Set();
  let size = null;
  while (position < data.length) {
    const length = data.readUInt32BE(position);
    const type = data.toString("latin1", position + 4, position + 8);
    types.add(type);
    if (type === "IHDR") size = [data.readUInt32BE(position + 8), data.readUInt32BE(position + 12)];
    position += 12 + length;
  }
  return { types: [...types].sort(), size };
}

/** The first pixel (top left, the page background) as [r, g, b]: after inflating the image data the first byte of a row is its
 *  filter type, and for the first pixel of the first row every filter leaves the bytes as they are. */
function topLeftPixel(file) {
  const data = readFileSync(file);
  let position = 8;
  const parts = [];
  let channels = 3;
  while (position < data.length) {
    const length = data.readUInt32BE(position);
    const type = data.toString("latin1", position + 4, position + 8);
    if (type === "IHDR") channels = data[position + 8 + 9] === 6 ? 4 : 3;   // colour type 6 is RGBA, 2 is RGB (8 bits each)
    if (type === "IDAT") parts.push(data.subarray(position + 8, position + 8 + length));
    position += 12 + length;
  }
  const raw = inflateSync(Buffer.concat(parts));
  assert.ok(channels === 3 || channels === 4);
  return [raw[1], raw[2], raw[3]];
}

test("the real data: it writes the three pictures at 1280 x 900 with no metadata, and does not touch the data folder", REAL, async () => {
  const out = mkdtempSync(path.join(tmpdir(), "shots-"));
  const dataDir = path.join(ROOT, "site", "data");
  const before = readdirSync(dataDir).map((name) => [name, statSync(path.join(dataDir, name)).mtimeMs]);
  try {
    const written = await takeScreenshots({ data: dataDir, out });

    assert.deepEqual(readdirSync(out).sort(), ["general-election.png", "party-share.png", "price-limit.png"]);
    assert.equal(written.length, 3);
    for (const name of readdirSync(out)) {
      const { types, size } = chunkTypes(path.join(out, name));
      assert.deepEqual(size, [1280, 900], name);
      assert.deepEqual(types, ["IDAT", "IEND", "IHDR"], `${name}: no text, EXIF or time chunks`);
    }
    const brightness = (name) => topLeftPixel(path.join(out, name)).reduce((a, b) => a + b, 0) / 3;
    for (const name of ["general-election.png", "party-share.png", "price-limit.png"]) {
      assert.ok(brightness(name) > 200, `${name}: all three pictures use the light theme`);
    }
    assert.deepEqual(readdirSync(dataDir).map((name) => [name, statSync(path.join(dataDir, name)).mtimeMs]), before);
  } finally { rmSync(out, { recursive: true, force: true }); }
});
