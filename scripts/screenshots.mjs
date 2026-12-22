#!/usr/bin/env node
// Retakes the README screenshots (docs/screenshots/*.png) from the built map data, in headless Chromium: one command, never by hand.
//
//   node scripts/screenshots.mjs                      # site/data -> docs/screenshots
//   node scripts/screenshots.mjs --data <folder> --out <folder>
//
// --data  the folder with meta.json and the .geojson files the build wrote (default site/data). It is only read.
// --out   where the three PNGs go (default docs/screenshots); the old ones are replaced only after all three were taken.
// Needs Node 22+ and Chrome or Chromium (CHROME_BIN=/path/to/chrome if it is not found). It starts a private static server on
// 127.0.0.1 for the page, so nothing leaves the machine. The pictures are 1280 x 900 and carry no metadata (nothing but the image).
// What they show comes from the data: the areas are found by name, so a data refresh retakes them with the new figures; the
// README's captions and the credits printed under the pictures stay as they are. Look at the pictures before committing them.
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { launch } from "../tests/e2e/browser.mjs";
import { serve } from "../tests/e2e/server.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SITE = path.join(ROOT, "site");

export const USAGE = `usage: node scripts/screenshots.mjs [--data <folder>] [--out <folder>]
  --data  the built map data (default: site/data); only read
  --out   where the three PNGs are written (default: docs/screenshots)
Needs Node 22+ and Chrome or Chromium; set CHROME_BIN=/path/to/chrome if it is not found.`;

export function parseArgs(argv) {
  const options = { data: path.join(ROOT, "site", "data"), out: path.join(ROOT, "docs", "screenshots"), help: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") options.help = true;
    else if (arg === "--data" || arg === "--out") {
      const value = argv[i + 1];
      if (value === undefined || value.startsWith("--")) throw new Error(`${arg} needs a folder`);
      options[arg.slice(2)] = path.resolve(value);
      i += 1;
    } else throw new Error(`unknown option '${arg}' (see --help)`);
  }
  return options;
}

const choose = (page, name, value) => page.evaluate(`document.querySelector('input[name="${name}"][value="${value}"]').click()`);
const settled = (page) => page.evaluate(`new Promise((resolve) => { const m = window.__vote.map; m.once("idle", () => resolve(true)); m.triggerRepaint(); })`);
const pixelOf = (page, lon, lat) => page.evaluate(`(() => { const r = window.__vote.map.getCanvas().getBoundingClientRect();
  const p = window.__vote.map.project([${lon}, ${lat}]); return { x: r.left + p.x, y: r.top + p.y }; })()`);

/** Click a point on the map that lies inside the named constituency, and wait until its details are pinned. */
async function pinConstituency(page, name, lon, lat) {
  const code = await page.evaluate(`(async () => { const data = await (await fetch("/data/constituencies.geojson")).json();
    return data.features.find((f) => f.properties.name === ${JSON.stringify(name)})?.properties.code ?? null; })()`);
  if (!code) throw new Error(`there is no constituency called ${name} in constituencies.geojson`);
  const { x, y } = await pixelOf(page, lon, lat);
  await page.click(x, y);
  await page.waitFor(`window.__vote.state().selectedCode === ${JSON.stringify(code)}`,
    { what: `${name} pinned (is the point ${lon}, ${lat} inside it?)`, timeout: 15_000 });
  await settled(page);
}

// The three pictures. Each is a function of a freshly opened page. The points are well inside the named areas.
const VIEWS = [
  { file: "general-election.png", scheme: null, show: async (page) => {
    await pinConstituency(page, "Sheffield Central", -1.47, 53.38);
  } },
  { file: "party-share.png", scheme: null, show: async (page) => {
    await choose(page, "layer", "share");
    await page.waitFor(`document.getElementById("legend-title").textContent.startsWith("Vote share: ")`, { what: "the share legend" });
    const set = await page.evaluate(`(() => { const s = document.getElementById("party"); s.value = "Reform UK";
      s.dispatchEvent(new Event("change", { bubbles: true })); return s.value; })()`);
    if (set !== "Reform UK") throw new Error("there is no party called Reform UK in the party list");
    await page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Reform UK"`, { what: "the Reform UK legend" });
    await settled(page);
  } },
  { file: "price-limit.png", scheme: null, show: async (page) => {
    await choose(page, "layer", "price");
    await page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`, { what: "the price legend" });
    await page.evaluate(`(() => { const n = document.getElementById("price-limit-number"); n.value = "400000";
      n.dispatchEvent(new Event("change", { bubbles: true })); })()`);
    await page.waitFor(`window.__vote.state().maxPrice === 400000`, { what: "the price limit" });
    await settled(page);
    await pinConstituency(page, "Cambridge", 0.13, 52.2);
  } },
];

/** Takes the three pictures into a temporary folder, then copies them to `out`. Returns the files written. */
export async function takeScreenshots({ data, out, log = () => {} }) {
  if (!existsSync(path.join(data, "meta.json"))) {
    throw new Error(`no map data in ${data}: build it first (./scripts/build.sh, or copy a build into site/data)`);
  }
  const staging = mkdtempSync(path.join(tmpdir(), "votemap-shots-"));
  const browser = await launch({ width: 1280, height: 900 });
  try {
    for (const view of VIEWS) {
      const server = await serve({ siteDir: SITE, dataDir: data });
      const page = await browser.newPage();
      try {
        if (view.scheme) await page.colourScheme(view.scheme);
        await page.goto(`${server.url}/`);
        await page.waitFor(`window.__vote?.state().dataset === "constituencies"`, { what: "the constituencies to load", timeout: 90_000 });
        await page.waitFor(`window.__vote.map.loaded() && window.__vote.map.queryRenderedFeatures({ layers: ["fill"] }).length > 0`,
          { what: "the areas to be drawn", timeout: 60_000 });
        await settled(page);
        await view.show(page);
        await page.screenshot(path.join(staging, view.file));
      } finally {
        await page.close().catch(() => {});
        await server.close();
      }
    }
    mkdirSync(out, { recursive: true });
    const written = [];
    for (const view of VIEWS) {
      copyFileSync(path.join(staging, view.file), path.join(out, view.file));
      written.push(path.join(out, view.file));
      log(`wrote ${path.join(out, view.file)}`);
    }
    return written;
  } finally {
    await browser.close();
    rmSync(staging, { recursive: true, force: true });
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  let options;
  try { options = parseArgs(process.argv.slice(2)); } catch (error) { console.error(`${error.message}\n${USAGE}`); process.exit(2); }
  if (options.help) { console.log(USAGE); process.exit(0); }
  try { await takeScreenshots({ data: options.data, out: options.out, log: console.log }); } catch (error) {
    console.error(`screenshots: ${error.message}`);
    process.exit(1);
  }
}
