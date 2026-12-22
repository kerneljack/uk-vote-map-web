// The real page in the real (headless) Chromium, on small invented data.
// Run: node --test tests/e2e   (or scripts/test-all.sh)
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { launch } from "./browser.mjs";
import { serve } from "./server.mjs";

const SITE = path.resolve(import.meta.dirname, "../../site");
const NASTY = "<img src=x onerror=window.__pwned=1>";

const box = (lon, lat, w = 0.3, h = 0.2) =>
  ({ type: "Polygon", coordinates: [[[lon, lat], [lon + w, lat], [lon + w, lat + h], [lon, lat + h], [lon, lat]]] });
const feature = (code, name, context, geometry, election, price) =>
  ({ type: "Feature", geometry, properties: { code, name, context, election, price } });
const won = (winner, colour, extra = {}) => ({ status: "won", winner, colour, ...extra });

function writeFixtureData(dir) {
  const files = {
    "meta.json": { as_of: "2026-09-30", party_colours: { Labour: "#E4003B", Conservative: "#0087DC", "Reform UK": "#12B6CF", "Green Party": "#02A95B" },
                   other_colour: "#6D6D6D", no_result_colour: "#BDBDBD" },
    "constituencies.geojson": { type: "FeatureCollection", features: [
      feature("E14000001", "Alderton", null, box(-0.50, 51.40), won("Labour", "#EB406C", { margin_votes: 200, margin_pct: 20.0, votes: { Labour: 600, Conservative: 400 }, total: 1000 }), { median: 155_000, count: 23 }),
      feature("E14000002", "Bexford", null, box(-0.15, 51.40), won("Conservative", "#0087DC", { margin_votes: 400, margin_pct: 40.0, votes: { Conservative: 700, Labour: 300 }, total: 1000 }), { median: null, count: 3 }),
      feature("E14000003", NASTY, null, box(-0.50, 51.65), won("Independent", "#6D6D6D", { margin_votes: 15, margin_pct: 0.0, votes: { Independent: 55, Labour: 40, "Reform UK": 5 }, total: 100 }), null),
      feature("E14000004", "Chorley", null, box(-0.15, 51.65), won("Speaker", "#6D6D6D", { margin_votes: 10_000, margin_pct: 30.0, votes: { Speaker: 10_000, "Green Party": 2_000 }, total: 12_000 }), null),
    ] },
    "wards.geojson": { type: "FeatureCollection", features: [
      feature("E05000001", "Abbey", "Swale", box(-0.50, 51.40), won("Labour", "#E4003B", { seats: { Labour: 1 }, votes: { Labour: 500, "Reform UK": 300 }, total: 800 }), { median: 210_000, count: 40 }),
      feature("E05000002", "Abbey", "Lincoln", box(-0.15, 51.40), { status: "split", winner: null, colour: "#BDBDBD", seats: { "Green Party": 1, "Reform UK": 1 }, votes: { "Green Party": 400, "Reform UK": 400 }, total: 800 }, { median: null, count: 4 }),
      feature("S13000001", "Glen", "Highland", box(-0.50, 51.65), null, null),
    ] },
    "divisions.geojson": { type: "FeatureCollection", features: [
      feature("E58000001", "Norfolk Division ED", "Norfolk", box(-0.50, 51.40), won("Reform UK", "#12B6CF", { seats: { "Reform UK": 1 }, votes: { "Reform UK": 700, Labour: 300 }, total: 1000 }), { median: 304_500, count: 10 }),
      feature("E58000002", "Suffolk Division ED", "Suffolk", box(-0.15, 51.40), null, { median: 250_000, count: 30 }),
    ] },
  };
  // the county outlines: Norfolk and Suffolk have county divisions (above); Kent and Essex have none, so only these outlines draw them
  const outline = (code, name, geometry) => ({ type: "Feature", properties: { code, name }, geometry });
  files["counties.geojson"] = { type: "FeatureCollection", features: [
    outline("E10000020", "Norfolk", box(-0.50, 51.40)), outline("E10000029", "Suffolk", box(-0.15, 51.40)),
    outline("E10000016", "Kent", box(-0.50, 51.65)), outline("E10000012", "Essex", box(-0.15, 51.65)),
  ] };
  mkdirSync(dir, { recursive: true });
  for (const [name, content] of Object.entries(files)) writeFileSync(path.join(dir, name), JSON.stringify(content));
}

let browser;
let dataDir;
before(async () => {
  browser = await launch();
  dataDir = mkdtempSync(path.join(tmpdir(), "fixture-data-"));
  writeFixtureData(dataDir);
});
after(async () => {
  await browser?.close();
  rmSync(dataDir, { recursive: true, force: true });
});

/** Open the page on its own server and page; wait until the first dataset is drawn. */
async function open({ failPaths = [], failOncePaths = [], delayPaths = {}, real = false, width, height } = {}) {
  const server = await serve({ siteDir: SITE, dataDir: real ? null : dataDir, failPaths, failOncePaths, delayPaths });
  const page = await browser.newPage();
  const done = async () => { await page.close().catch(() => {}); await server.close(); };
  try {
    if (width) await page.resize(width, height);
    await page.goto(`${server.url}/`);
    await page.waitFor(`window.__vote?.state().dataset === "constituencies"`, { what: "constituencies to load", timeout: 90_000 });
    await page.waitFor(`window.__vote.map.loaded() && window.__vote.map.queryRenderedFeatures({ layers: ["fill"] }).length > 0`,
      { what: "areas to be drawn", timeout: 30_000 });
  } catch (error) {
    await done();                       // never leave a server or a page behind when the opening fails
    throw error;
  }
  return { page, server, done };
}

const legend = (page) => page.evaluate(`[...document.querySelectorAll("#legend-list li")].map((li) => li.textContent)`);
const detailsText = (page) => page.evaluate(`document.getElementById("details-body").innerText`);
const choose = (page, name, value) => page.evaluate(`document.querySelector('input[name="${name}"][value="${value}"]').click()`);
const state = (page) => page.evaluate(`window.__vote.state()`);

/** Page pixel position of a longitude/latitude, once the map has settled. */
async function pixelOf(page, lon, lat) {
  return page.evaluate(`(() => { const r = window.__vote.map.getCanvas().getBoundingClientRect();
    const p = window.__vote.map.project([${lon}, ${lat}]); return { x: r.left + p.x, y: r.top + p.y }; })()`);
}
async function frame(page, west, south, east, north) {
  // (fitBounds returns the map itself, which cannot be sent back through the protocol: return a plain value)
  await page.evaluate(`(window.__vote.map.fitBounds([[${west}, ${south}], [${east}, ${north}]], { animate: false }), true)`);
  await page.waitFor(`window.__vote.map.loaded() && !window.__vote.map.isMoving()`, { what: "the map to settle" });
}

test("loads cleanly, draws the constituencies, and lists the parties in the legend", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    assert.deepEqual(t.page.problems, [], "no console errors, no blocked requests, no policy violations");
    assert.equal(await page_text(t.page, "status"), "Data as of September 2026.");
    assert.equal(await t.page.evaluate(`document.title`), "Great Britain elections and house prices");
    assert.deepEqual((await legend(t.page)).sort(), ["Conservative (1)", "Independent (1)", "Labour (1)", "Speaker (1)"]);
    const size = await t.page.evaluate(`(() => { const c = window.__vote.map.getCanvas(); return [c.clientWidth, c.clientHeight]; })()`);
    assert.ok(size[0] > 600 && size[1] > 300, `the map canvas has a real size: ${size}`);
    assert.equal(await t.page.evaluate(`document.getElementById("local-set-group").hidden`), true);
  } finally { await t.done(); }
});

const page_text = (page, id) => page.evaluate(`document.getElementById("${id}").textContent`);

const WHOLE_UK = [[-8.7, 49.8], [1.8, 60.9]];

for (const [label, width, height] of [["a wide screen", 1280, 900], ["a phone", 390, 800]]) {
  test(`the first view shows the whole of the UK on ${label}, not an empty corner`, { timeout: 180_000 }, async () => {
    const t = await open({ width, height });
    try {
      const view = await t.page.evaluate(`(() => { const b = window.__vote.map.getBounds();
        return { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() }; })()`);
      assert.ok(view.west <= WHOLE_UK[0][0] && view.south <= WHOLE_UK[0][1], `south-west corner is visible: ${JSON.stringify(view)}`);
      assert.ok(view.east >= WHOLE_UK[1][0] && view.north >= WHOLE_UK[1][1], `north-east corner is visible: ${JSON.stringify(view)}`);
      const London = await pixelOf(t.page, -0.12, 51.5);
      const canvas = await t.page.evaluate(`(() => { const r = window.__vote.map.getCanvas().getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right }; })()`);
      assert.ok(London.y > canvas.top && London.y < canvas.bottom && London.x > canvas.left && London.x < canvas.right,
        `London is on the canvas: ${JSON.stringify({ London, canvas })}`);
    } finally { await t.done(); }
  });
}

test("searching finds an area, choosing it selects and zooms to it and shows its figures", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("alder");
    await t.page.waitFor(`document.querySelectorAll("#search-results [role=option]").length === 1`, { what: "one match" });
    assert.equal(await t.page.evaluate(`document.getElementById("search").getAttribute("aria-expanded")`), "true");
    assert.equal(await t.page.evaluate(`document.querySelector("#search-results [role=option]").textContent`), "Alderton");
    const zoomBefore = await t.page.evaluate(`window.__vote.map.getZoom()`);

    await t.page.press("ArrowDown");
    assert.equal(await t.page.evaluate(`document.getElementById("search").getAttribute("aria-activedescendant")`), "search-option-0");
    await t.page.press("Enter");

    await t.page.waitFor(`window.__vote.state().selectedCode === "E14000001"`, { what: "the area to be selected" });
    const text = await detailsText(t.page);
    for (const expected of ["Alderton", "Won by Labour", "Majority: 200 votes (20.0% of votes cast)",
                            "Median price: £155,000", "Based on 23 sales in the 12 months to September 2026"]) {
      assert.ok(text.includes(expected), `details should say "${expected}" but say:\n${text}`);
    }
    await t.page.waitFor(`window.__vote.map.getZoom() > ${zoomBefore} + 1`, { what: "the map to zoom in" });
    assert.equal(await t.page.evaluate(`document.getElementById("search-results").hidden`), true, "the list closes");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("an area name that looks like markup is shown as text and runs nothing", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("img");
    await t.page.waitFor(`document.querySelectorAll("#search-results [role=option]").length === 1`, { what: "the match" });
    assert.equal(await t.page.evaluate(`document.querySelector("#search-results [role=option]").textContent`), NASTY);
    await t.page.press("ArrowDown");
    await t.page.press("Enter");
    await t.page.waitFor(`window.__vote.state().selectedCode === "E14000003"`);
    assert.equal(await t.page.evaluate(`document.querySelector("#details-body h3").textContent`), NASTY);
    assert.equal(await t.page.evaluate(`document.querySelectorAll("img").length`), 0, "no element was created from the name");
    assert.equal(await t.page.evaluate(`window.__pwned`), undefined, "no handler from the name ran");
    assert.ok((await detailsText(t.page)).includes("Majority: 15 votes (under 0.1% of votes cast)"));
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("switching to house prices recolours the map and gives a price legend with counts", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`, { what: "the price legend" });
    const entries = await legend(t.page);
    assert.equal(entries.length, 8 + 2, "eight price classes, then 'too few sales' and 'no price data'");
    assert.equal(entries[0], "Under £150k (0)");
    assert.equal(entries[1], "£150k to £200k (1)");                      // Alderton £155,000
    assert.ok(entries.includes("Too few sales for a median (1)"));       // Bexford
    assert.ok(entries.includes("No price data (2)"));                    // the nasty-named seat and Chorley
    assert.deepEqual(await t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`), ["get", "fill_price_light"]);
    assert.ok((await t.page.evaluate(`document.getElementById("legend-note").textContent`)).includes("12 months to September 2026"));

    await choose(t.page, "layer", "party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    assert.deepEqual(await t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`), ["get", "fill_party_light"]);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("local elections: wards load, same-named wards are told apart by council, divisions are a sub-choice", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards to load" });
    assert.equal(await t.page.evaluate(`document.getElementById("local-set-group").hidden`), false);
    assert.deepEqual((await legend(t.page)).sort(), ["Labour (1)", "No clear winner (1)", "No election here (1)"]);

    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("abbey");
    await t.page.waitFor(`document.querySelectorAll("#search-results [role=option]").length === 2`, { what: "two Abbeys" });
    assert.deepEqual(await t.page.evaluate(`[...document.querySelectorAll("#search-results [role=option]")].map((o) => o.textContent)`),
      ["Abbey, Lincoln", "Abbey, Swale"]);
    await t.page.press("ArrowDown");
    await t.page.press("ArrowDown");
    await t.page.press("Enter");
    await t.page.waitFor(`window.__vote.state().selectedCode === "E05000001"`, { what: "the Swale ward" });
    const text = await detailsText(t.page);
    assert.ok(text.includes("Swale") && text.includes("Won by Labour (1 seat)"), text);

    await choose(t.page, "localSet", "divisions");
    await t.page.waitFor(`window.__vote.state().dataset === "divisions"`, { what: "divisions to load" });
    assert.ok((await legend(t.page)).includes("Reform UK (1)"));
    assert.equal(await t.page.evaluate(`window.__vote.state().selectedCode`), null, "a selection never survives a change of areas");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("hovering shows an area, clicking pins it, and clicking empty space unpins it", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await frame(t.page, -0.60, 51.30, 0.30, 51.95);
    const alderton = await pixelOf(t.page, -0.35, 51.50);
    const bexford = await pixelOf(t.page, 0.0, 51.50);
    const nowhere = await pixelOf(t.page, 0.25, 51.32);

    await t.page.mouse("mouseMoved", alderton.x, alderton.y, { button: "none", clickCount: 0 });
    await t.page.waitFor(`window.__vote.state().hoveredCode === "E14000001"`, { what: "hover over Alderton" });
    assert.ok((await detailsText(t.page)).includes("Alderton"));

    await t.page.mouse("mouseMoved", bexford.x, bexford.y, { button: "none", clickCount: 0 });
    await t.page.waitFor(`window.__vote.state().hoveredCode === "E14000002"`, { what: "hover over Bexford" });
    assert.ok((await detailsText(t.page)).includes("Bexford"));

    await t.page.click(alderton.x, alderton.y);
    await t.page.waitFor(`window.__vote.state().selectedCode === "E14000001"`, { what: "click to select" });
    await t.page.mouse("mouseMoved", bexford.x, bexford.y, { button: "none", clickCount: 0 });
    await t.page.waitFor(`window.__vote.state().hoveredCode === "E14000002"`);
    assert.ok((await detailsText(t.page)).includes("Alderton"), "a pinned area stays shown while hovering others");

    await t.page.click(nowhere.x, nowhere.y);
    await t.page.waitFor(`window.__vote.state().selectedCode === null`, { what: "click on empty space to unpin" });
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

/** Wait until the map has finished reacting to the last change (MapLibre applies a changed filter asynchronously, in a worker). */
const settled = (page) => page.evaluate(`new Promise((resolve) => { const m = window.__vote.map; m.once("idle", () => resolve(true)); m.triggerRepaint(); })`);

/** The RGB the map actually painted at a longitude/latitude. WebGL only allows reading the canvas during a render,
 *  so ask for a repaint and read inside it. */
const paintedAt = async (page, lon, lat) => { await settled(page); return paintedNow(page, lon, lat); };
const paintedNow = (page, lon, lat) => page.evaluate(`new Promise((resolve, reject) => {
  const map = window.__vote.map;
  const canvas = map.getCanvas();
  const gl = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
  if (!gl) return reject(new Error("no WebGL context"));
  map.once("render", () => {
    const ratio = canvas.width / canvas.clientWidth;
    const p = map.project([${lon}, ${lat}]);
    const out = new Uint8Array(4);
    gl.readPixels(Math.round(p.x * ratio), Math.round(canvas.height - p.y * ratio), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, out);
    resolve([out[0], out[1], out[2]]);
  });
  map.triggerRepaint();
})`);

const partyOptionsOf = (page) => page.evaluate(`[...document.querySelectorAll("#party option")].map((o) => o.value)`);
const setParty = (page, party) => page.evaluate(`(() => { const s = document.getElementById("party"); s.value = ${JSON.stringify(party)}; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
const bandOfArea = (page, code) => page.evaluate(`window.__vote.map.getFeatureState({ source: "areas", id: ${JSON.stringify(code)} }).band ?? null`);

test("vote share: choosing it shows a party list, the most contested party first, and bands from 0 to its highest share", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    assert.equal(await t.page.evaluate(`document.getElementById("party-group").hidden`), true, "no party list until the share layer is chosen");
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`, { what: "the share legend" });
    assert.equal(await t.page.evaluate(`document.getElementById("party-group").hidden`), false);
    assert.deepEqual(await partyOptionsOf(t.page), ["Labour", "Conservative", "Green Party", "Independent", "Reform UK", "Speaker"]);
    assert.equal(await t.page.evaluate(`document.getElementById("party").value`), "Labour");
    assert.equal(await t.page.evaluate(`document.querySelector("#party option").textContent`), "Labour (3 areas)");
    // Labour: 60% in Alderton, 30% in Bexford, 40% in the independent's seat; did not stand in Chorley. Highest 60: bands of 12.
    assert.deepEqual(await legend(t.page), [
      "0% to 12% (0)", "12% to 24% (0)", "24% to 36% (1)", "36% to 48% (1)", "48% to 60% (1)",
      "Did not stand (1)"]);       // an empty grey row is not listed
    assert.equal(await bandOfArea(t.page, "E14000001"), 4);
    assert.equal(await bandOfArea(t.page, "E14000002"), 2);
    assert.equal(await bandOfArea(t.page, "E14000003"), 3);
    assert.equal(await bandOfArea(t.page, "E14000004"), null, "an area where the party did not stand has no band");
    assert.match(await t.page.evaluate(`JSON.stringify(window.__vote.map.getPaintProperty("fill", "fill-color"))`), /feature-state.*band/);
    const expression = await t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`);
    assert.equal(expression[0], "step");
    assert.equal(expression[2], "#e1e0d9", "an area with no band (party did not stand) is painted the neutral grey");
    assert.equal(expression.length, 3 + 5 * 2, "grey, then one colour for each of the five bands");
    assert.ok((await t.page.evaluate(`document.getElementById("legend-note").textContent`)).includes("60%"), "the note names the highest share");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("vote share: choosing another party redraws the legend and bands, and going back to winners restores the map", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    await setParty(t.page, "Conservative");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Conservative"`, { what: "Conservative legend" });
    // Conservative: 40% and 70%; highest 70, bands of 14: 40 -> band 2, 70 -> band 4. Labour-only areas are cleared.
    assert.equal(await bandOfArea(t.page, "E14000001"), 2);
    assert.equal(await bandOfArea(t.page, "E14000002"), 4);
    assert.equal(await bandOfArea(t.page, "E14000003"), null);
    assert.equal((await t.page.evaluate(`window.__vote.state()`)).party, "Conservative");
    assert.deepEqual((await legend(t.page)).slice(5), ["Did not stand (2)"]);
    await choose(t.page, "layer", "party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    assert.equal(await t.page.evaluate(`document.getElementById("party-group").hidden`), true);
    assert.deepEqual(await t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`), ["get", "fill_party_light"]);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("vote share: the details panel gives the share, the votes and the total, or says the party did not stand", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    await frame(t.page, -0.55, 51.35, 0.2, 51.9);
    const alderton = await pixelOf(t.page, -0.35, 51.5);
    await t.page.click(alderton.x, alderton.y);
    await t.page.waitFor(`document.getElementById("details-title") && document.getElementById("details-body").innerText.includes("Alderton")`, { what: "Alderton details" });
    const text = await detailsText(t.page);
    assert.ok(text.includes("Vote share: Labour"), text);
    assert.ok(text.includes("60.0% of votes (600 of 1,000)"), text);
    const chorley = await pixelOf(t.page, -0.0, 51.75);
    await t.page.click(chorley.x, chorley.y);
    await t.page.waitFor(`document.getElementById("details-body").innerText.includes("Chorley")`, { what: "Chorley details" });
    assert.ok((await detailsText(t.page)).includes("Labour did not stand here"));
  } finally { await t.done(); }
});

test("vote share: the map really paints a band colour where the party stood and the neutral grey where it did not", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    await frame(t.page, -0.55, 51.35, 0.2, 51.9);
    await t.page.waitFor(`window.__vote.map.loaded()`);
    assert.deepEqual(await paintedAt(t.page, -0.35, 51.5), [228, 0, 59], "Alderton (Labour 60%, the highest): the party's own colour");
    assert.deepEqual(await paintedAt(t.page, 0.0, 51.75), [225, 224, 217], "Chorley (Labour did not stand): the neutral grey, not the weakest band");
    await setParty(t.page, "Green Party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Green Party"`);
    assert.deepEqual(await paintedAt(t.page, 0.0, 51.75), [2, 169, 91], "Chorley is Green's only area, so it is the highest share: the Green colour");
    assert.deepEqual(await paintedAt(t.page, -0.35, 51.5), [225, 224, 217], "Alderton: Green did not stand");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("vote share: once the winners are shown again the details no longer carry a share section", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    await choose(t.page, "layer", "party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    await frame(t.page, -0.55, 51.35, 0.2, 51.9);
    const alderton = await pixelOf(t.page, -0.35, 51.5);
    await t.page.click(alderton.x, alderton.y);
    await t.page.waitFor(`document.getElementById("details-body").innerText.includes("Alderton")`, { what: "Alderton details" });
    const text = await detailsText(t.page);
    assert.ok(!text.includes("Vote share"), text);
    assert.ok(text.includes("Won by Labour"), text);
  } finally { await t.done(); }
});

test("vote share: the chosen party carries over to local elections when it stood there, otherwise the most contested is chosen", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards" });
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`, { what: "Labour still chosen" });
    assert.deepEqual((await partyOptionsOf(t.page)).slice(0, 1), ["Reform UK"], "the party list is for the wards: Reform UK stood in two");
    assert.equal((await t.page.evaluate(`window.__vote.state()`)).party, "Labour");
    assert.equal(await t.page.evaluate(`document.getElementById("party").value`), "Labour", "the list shows the party in use, not just its first entry");
    await setParty(t.page, "Green Party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Green Party"`);
    await choose(t.page, "localSet", "divisions");
    await t.page.waitFor(`window.__vote.state().dataset === "divisions"`, { what: "divisions" });
    // no "Green Party" among the divisions: fall back to the first of their list (Labour and Reform UK stood in one each: by name)
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`, { what: "fallback to Labour" });
    assert.deepEqual(await partyOptionsOf(t.page), ["Labour", "Reform UK"]);
    assert.equal(await t.page.evaluate(`document.getElementById("party").value`), "Labour", "the list shows the party actually used");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("vote share: dark mode uses the dark band colours", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Labour"`);
    const first = `getComputedStyle(document.querySelector("#legend-list .swatch")).backgroundColor`;
    const light = await t.page.evaluate(first);
    await t.page.colourScheme("dark");
    await t.page.waitFor(`window.__vote.state().theme === "dark"`);
    await t.page.waitFor(`getComputedStyle(document.querySelector("#legend-list .swatch")).backgroundColor !== ${JSON.stringify(light)}`, { what: "dark band colour" });
    assert.notEqual(await t.page.evaluate(first), light);
    const last = await t.page.evaluate(`getComputedStyle(document.querySelectorAll("#legend-list .swatch")[4]).backgroundColor`);
    assert.equal(last, "rgb(228, 0, 59)", "the strongest band is the party's own colour in both themes");
  } finally { await t.done(); }
});

test("dark mode recolours the background and the price swatches from the dark ramp", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    const iconFilter = `getComputedStyle(document.querySelector(".maplibregl-ctrl-icon")).filter`;
    assert.equal(await t.page.evaluate(iconFilter), "none", "in light mode the zoom icons are drawn as designed");
    await t.page.colourScheme("dark");
    await t.page.waitFor(`window.__vote.state().theme === "dark"`, { what: "dark theme" });
    assert.match(await t.page.evaluate(iconFilter), /invert/, "in dark mode the dark zoom icons are inverted so they stay visible");
    assert.equal(await t.page.evaluate(`window.__vote.map.getPaintProperty("background", "background-color")`), "#1a1a19");
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    assert.deepEqual(await t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`), ["get", "fill_price_dark"]);
    assert.equal(await t.page.evaluate(`getComputedStyle(document.querySelector("#legend-list .swatch")).backgroundColor`),
      "rgb(91, 69, 144)");                               // dark ramp class 0: #5b4590
    await t.page.colourScheme("light");
    await t.page.waitFor(`window.__vote.state().theme === "light"`, { what: "light theme" });
    assert.equal(await t.page.evaluate(`getComputedStyle(document.querySelector("#legend-list .swatch")).backgroundColor`),
      "rgb(184, 168, 238)");                             // light ramp class 0: #b8a8ee
    assert.deepEqual(t.page.problems.filter((p) => !p.includes("Failed to load resource")), []);
  } finally { await t.done(); }
});

test("when a dataset cannot be loaded the reader is told, and the controls go back to what is shown", { timeout: 180_000 }, async () => {
  const t = await open({ failPaths: ["/data/wards.geojson"] });
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`document.getElementById("status").classList.contains("error")`, { what: "an error message" });
    const status = await page_text(t.page, "status");
    assert.ok(status.startsWith("Could not load the map data"), status);
    assert.equal(await t.page.evaluate(`document.getElementById("status").getAttribute("role")`), "alert");
    assert.equal(await t.page.evaluate(`document.querySelector('input[name="view"]:checked').value`), "general",
      "the radio goes back to what is actually on the map");
    assert.equal(await t.page.evaluate(`document.getElementById("local-set-group").hidden`), true);
    assert.equal((await state(t.page)).view, "general");
    assert.equal((await state(t.page)).dataset, "constituencies");
    assert.deepEqual((await legend(t.page)).sort(), ["Conservative (1)", "Independent (1)", "Labour (1)", "Speaker (1)"]);

    await choose(t.page, "layer", "price");                   // the page still works afterwards
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    assert.equal(await t.page.evaluate(`document.getElementById("status").classList.contains("error")`), false);
  } finally { await t.done(); }
});

test("a slow load never overwrites a newer choice made while it was still loading", { timeout: 180_000 }, async () => {
  const t = await open({ delayPaths: { "/data/wards.geojson": 1500 } });
  try {
    await choose(t.page, "view", "local");           // the wards start to load slowly...
    await choose(t.page, "view", "general");         // ...and the reader changes their mind straight away
    await t.page.waitFor(`window.__vote.state().view === "general"`, { what: "the general election to be chosen" });
    await new Promise((resolve) => setTimeout(resolve, 2500));      // let the slow wards response arrive
    const s = await state(t.page);
    assert.equal(s.view, "general");
    assert.equal(s.dataset, "constituencies", "the late wards data must not replace the newer choice");
    assert.equal(await t.page.evaluate(`document.querySelector('input[name="view"]:checked').value`), "general");
    assert.equal(await t.page.evaluate(`document.getElementById("local-set-group").hidden`), true);
    assert.deepEqual((await legend(t.page)).sort(), ["Conservative (1)", "Independent (1)", "Labour (1)", "Speaker (1)"]);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("the search box works from the keyboard alone and closes with Escape", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("e");
    assert.equal(await t.page.evaluate(`document.getElementById("search-results").hidden`), true, "one letter is too short to search");
    await t.page.type("x");
    await t.page.waitFor(`document.querySelectorAll("#search-results [role=option]").length === 1`, { what: "Bexford" });
    await t.page.press("Escape");
    assert.equal(await t.page.evaluate(`document.getElementById("search-results").hidden`), true);
    assert.equal(await t.page.evaluate(`document.getElementById("search").getAttribute("aria-expanded")`), "false");
    // The first Escape closes the list but keeps what was typed. (A search box would otherwise clear itself.)
    assert.equal(await t.page.evaluate(`document.getElementById("search").value`), "ex");
    await t.page.type("zzzz");
    await t.page.waitFor(`document.querySelector("#search-results .none")?.textContent === "No area matches"`, { what: "the no-match message" });
    assert.equal(await t.page.evaluate(`document.querySelectorAll("#search-results [role=option]").length`), 0);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("on a phone the map comes first and the panels sit below it", { timeout: 180_000 }, async () => {
  const t = await open({ width: 390, height: 800 });
  try {
    const layout = await t.page.evaluate(`(() => {
      const rect = (id) => { const r = document.getElementById(id).getBoundingClientRect(); return { top: r.top, bottom: r.bottom, height: r.height }; };
      return { map: rect("map"), details: rect("details"), legend: rect("legend"), width: document.documentElement.scrollWidth }; })()`);
    assert.ok(layout.map.height >= 320, `the map is tall enough to use: ${layout.map.height}`);
    assert.ok(layout.details.top >= layout.map.bottom - 1, "details are below the map, not on top of it");
    assert.ok(layout.legend.top >= layout.map.bottom - 1, "the legend is below the map too");
    assert.ok(layout.width <= 391, `nothing forces sideways scrolling: ${layout.width}`);
  } finally { await t.done(); }
});

// Counts read from the data file itself (the map covers Great Britain: the build leaves Northern Ireland out), never typed in.
const featureCount = (file) => JSON.parse(readFileSync(path.join(SITE, "data", file), "utf8")).features.length;
const codesOf = (file) => JSON.parse(readFileSync(path.join(SITE, "data", file), "utf8")).features.map((f) => f.properties.code);

test("the real data loads cleanly and the real legend counts add up", { timeout: 300_000, skip: !existsSync(path.join(SITE, "data", "meta.json")) }, async () => {
  const t = await open({ real: true });
  try {
    assert.deepEqual(t.page.problems, []);
    const entries = await legend(t.page);
    assert.ok(entries.includes("Labour (411)"), entries.join(" | "));
    assert.ok(entries.includes("Conservative (121)"));
    const total = entries.map((e) => Number(/\(([\d,]+)\)$/.exec(e)[1].replace(/,/g, ""))).reduce((a, b) => a + b, 0);
    assert.equal(total, featureCount("constituencies.geojson"), "every constituency is in exactly one legend entry");
    for (const file of ["constituencies.geojson", "wards.geojson", "divisions.geojson", "counties.geojson"]) {
      assert.deepEqual(codesOf(file).filter((code) => code.startsWith("N")), [], `${file}: Northern Ireland is not mapped`);
    }
    assert.equal(await page_text(t.page, "status"), "Data as of September 2026.");

    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("hendon");
    await t.page.waitFor(`document.querySelector("#search-results [role=option]")?.textContent === "Hendon"`, { what: "Hendon" });
    await t.page.press("ArrowDown");
    await t.page.press("Enter");
    await t.page.waitFor(`window.__vote.state().selectedCode === "E14001279"`, { what: "Hendon selected" });
    const text = await detailsText(t.page);
    assert.ok(text.includes("Majority: 15 votes (under 0.1% of votes cast)") && text.includes("Median price: £495,000"), text);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

const REAL = { timeout: 300_000, skip: !existsSync(path.join(SITE, "data", "meta.json")) };
const sumOfCounts = (entries) => entries.map((e) => Number(/\(([\d,]+)\)$/.exec(e)[1].replace(/,/g, ""))).reduce((a, b) => a + b, 0);

test("the real data: Reform UK's best seat is shown with exactly the share worked out from the data file", REAL, async () => {
  // plain arithmetic on the file, independent of the page's own share code
  const seats = JSON.parse(readFileSync(path.join(SITE, "data", "constituencies.geojson"), "utf8")).features.map((f) => f.properties);
  const best = seats.filter((s) => s.election.votes["Reform UK"] !== undefined)
    .map((s) => ({ s, pct: (100 * s.election.votes["Reform UK"]) / s.election.total }))
    .sort((a, b) => b.pct - a.pct)[0];
  const expected = `${best.pct.toFixed(1)}% of votes (${best.s.election.votes["Reform UK"].toLocaleString("en-GB")} of ${best.s.election.total.toLocaleString("en-GB")})`;
  const t = await open({ real: true });
  try {
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent.startsWith("Vote share: ")`, { what: "share legend" });
    await setParty(t.page, "Reform UK");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Vote share: Reform UK"`);
    const entries = await legend(t.page);
    assert.equal(sumOfCounts(entries), featureCount("constituencies.geojson"), `every seat is in exactly one legend row: ${entries.join(" | ")}`);
    assert.ok(entries[4].startsWith(`${(0.8 * best.pct).toFixed(0)}% to ${best.pct.toFixed(0)}%`), `the top band ends at the best share: ${entries[4]}`);
    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type(best.s.name.toLowerCase());
    await t.page.waitFor(`document.querySelector("#search-results [role=option]")?.textContent.startsWith(${JSON.stringify(best.s.name)})`, { what: best.s.name });
    await t.page.press("ArrowDown");
    await t.page.press("Enter");
    await t.page.waitFor(`window.__vote.state().selectedCode === ${JSON.stringify(best.s.code)}`, { what: "the seat selected" });
    const text = await detailsText(t.page);
    assert.ok(text.includes(`Vote share: Reform UK`) && text.includes(expected), `${expected} | ${text}`);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("the real data: all the wards take a party's share quickly and every ward is counted once", REAL, async () => {
  const t = await open({ real: true });
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards", timeout: 120_000 });
    const started = Date.now();
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent.startsWith("Vote share: ")`, { what: "share legend on wards", timeout: 60_000 });
    const seconds = (Date.now() - started) / 1000;
    const entries = await legend(t.page);
    const wards = featureCount("wards.geojson");
    assert.equal(sumOfCounts(entries), wards, `every ward is in exactly one row: ${entries.join(" | ")}`);
    assert.ok(entries.includes(`No election here (${wards - 2443})`) || entries.some((e) => e.startsWith("No election here")), entries.join(" | "));
    assert.ok(seconds < 20, `painting every ward took ${seconds}s`);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

// ---------- the house-price slider ----------
const setSlider = (page, value) => page.evaluate(`(() => { const s = document.getElementById("price-limit"); s.value = ${value};
  s.dispatchEvent(new Event("input", { bubbles: true })); })()`);
const typeLimit = (page, text) => page.evaluate(`(() => { const n = document.getElementById("price-limit-number"); n.value = ${JSON.stringify(text)};
  n.dispatchEvent(new Event("change", { bubbles: true })); })()`);
const sliderInfo = (page) => page.evaluate(`(() => { const s = document.getElementById("price-limit");
  return { min: Number(s.min), max: Number(s.max), step: Number(s.step), value: Number(s.value),
           text: document.getElementById("price-limit-summary").textContent, box: document.getElementById("price-limit-number").value,
           hidden: document.getElementById("price-filter-group").hidden }; })()`);
const maxPrice = (page) => page.evaluate(`window.__vote.state().maxPrice`);
const DISABLED = [255, 255, 255];                      // the light theme's fill for an area the price limit rules out, #ffffff
const NORFOLK_COLOUR = [104, 73, 171];                 // £304,500: class 4 of the light ramp, #6849ab
const SUFFOLK_COLOUR = [124, 94, 194];                 // £250,000: class 3 of the light ramp, #7c5ec2

/** Open the page on the fixture's county divisions (Norfolk £304,500 and Suffolk £250,000) in the price view, both areas in frame. */
async function openDivisionPrices() {
  const t = await open();
  await choose(t.page, "view", "local");
  await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards" });
  await choose(t.page, "localSet", "divisions");
  await t.page.waitFor(`window.__vote.state().dataset === "divisions"`, { what: "divisions" });
  await choose(t.page, "layer", "price");
  await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
  await frame(t.page, -0.55, 51.35, 0.2, 51.75);
  await t.page.waitFor(`window.__vote.map.loaded()`);
  return t;
}
const NORFOLK = [-0.35, 51.5];
const SUFFOLK = [0.0, 51.5];

test("price slider: it exists only in the house-price view and starts at no limit", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    assert.equal((await sliderInfo(t.page)).hidden, true, "winners view: no slider");
    await choose(t.page, "layer", "share");
    await t.page.waitFor(`document.getElementById("legend-title").textContent.startsWith("Vote share")`);
    assert.equal((await sliderInfo(t.page)).hidden, true, "share view: no slider");
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    // the fixture's constituencies have one priced seat, Alderton at £155,000: the slider runs £150,000 to £160,000
    assert.deepEqual(await sliderInfo(t.page), { min: 150_000, max: 160_000, step: 10_000, value: 160_000,
      text: "No limit: all 1 priced area", box: "", hidden: false });
    assert.equal(await maxPrice(t.page), null);
    await choose(t.page, "layer", "party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    assert.equal((await sliderInfo(t.page)).hidden, true);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: moving it greys out every area above the price, keeps the outlines, and keeps the colours, legend and summary in step", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    assert.deepEqual(await sliderInfo(t.page), { min: 250_000, max: 310_000, step: 10_000, value: 310_000,
      text: "No limit: all 2 priced areas", box: "", hidden: false });
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), NORFOLK_COLOUR, "Norfolk £304,500 is class 4 (#6849ab)");

    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`, { what: "the limit" });
    assert.equal((await sliderInfo(t.page)).text, "Up to £280,000: 1 of 2 priced areas");
    assert.deepEqual(await legend(t.page), ["£250k to £300k (1)"], "only the band that still has an area");
    const note = await page_text(t.page, "legend-note");
    assert.ok(note.includes("above £280,000") && note.includes("empty outlines") && note.includes("point at one to see its name") && !note.includes("white"), note);
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), DISABLED, "Norfolk is above £280,000: filled white");
    assert.deepEqual(await paintedAt(t.page, ...SUFFOLK), SUFFOLK_COLOUR, "Suffolk £250,000 keeps its class 3 colour");
    assert.equal(await t.page.evaluate(`window.__vote.map.getFilter("outline") ?? null`), null, "every area keeps its outline");
    assert.equal(await t.page.evaluate(`window.__vote.map.getFilter("fill") ?? null`), null, "and stays on the map");

    await setSlider(t.page, 310_000);                       // the top of the slider is no limit again
    await t.page.waitFor(`window.__vote.state().maxPrice === null`, { what: "no limit" });
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), NORFOLK_COLOUR);
    assert.equal((await sliderInfo(t.page)).text, "No limit: all 2 priced areas");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: an area exactly at the limit stays, and the lowest position still shows the cheapest area", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await setSlider(t.page, 250_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 250000`);
    assert.deepEqual(await paintedAt(t.page, ...SUFFOLK), SUFFOLK_COLOUR, "Suffolk's median is exactly £250,000: at the limit counts");
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), DISABLED);
    await typeLimit(t.page, "249999");                        // below the slider's range: held at its lowest position
    await t.page.waitFor(`window.__vote.state().maxPrice === 250000`);
    assert.deepEqual(await paintedAt(t.page, ...SUFFOLK), SUFFOLK_COLOUR);
  } finally { await t.done(); }
});

test("price slider: a price can be typed, with k and m and commas, and unreadable text changes nothing", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await typeLimit(t.page, "300K");
    await t.page.waitFor(`window.__vote.state().maxPrice === 300000`, { what: "300K" });
    let info = await sliderInfo(t.page);
    assert.equal(info.value, 300_000, "the slider follows the typed value");
    assert.equal(info.box, "300000", "the box shows the number that was understood");
    assert.equal(info.text, "Up to £300,000: 1 of 2 priced areas");
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), DISABLED, "Norfolk £304,500 is above £300,000");

    await typeLimit(t.page, "banana");
    info = await sliderInfo(t.page);
    assert.equal(await maxPrice(t.page), 300_000, "an unreadable price changes nothing");
    assert.equal(info.box, "300000", "and the box goes back to the current value");
    assert.ok((await page_text(t.page, "status")).includes("banana"), "the reader is told what could not be read");

    await typeLimit(t.page, "£5,000,000");                    // above the dearest area: the same as no limit
    await t.page.waitFor(`window.__vote.state().maxPrice === null`);
    info = await sliderInfo(t.page);
    assert.deepEqual([info.value, info.box], [310_000, ""]);
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), NORFOLK_COLOUR, "everything is back");

    await typeLimit(t.page, "280000");
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await typeLimit(t.page, "");                              // an empty box is no limit
    await t.page.waitFor(`window.__vote.state().maxPrice === null`);
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), NORFOLK_COLOUR);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: switching to other areas starts again at no limit, because prices differ a lot between them", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await choose(t.page, "localSet", "wards");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`);
    assert.equal(await maxPrice(t.page), null);
    // the fixture's wards have one priced ward, Abbey (Swale) at £210,000
    assert.deepEqual(await sliderInfo(t.page), { min: 210_000, max: 220_000, step: 10_000, value: 220_000,
      text: "No limit: all 1 priced area", box: "", hidden: false });
    await choose(t.page, "localSet", "divisions");
    await t.page.waitFor(`window.__vote.state().dataset === "divisions"`);
    assert.equal(await maxPrice(t.page), null);
    assert.equal((await sliderInfo(t.page)).value, 310_000);
  } finally { await t.done(); }
});

test("price slider: a greyed-out area can still be pointed at: its name, its figures, its border and why it is greyed out are shown", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await settled(t.page);
    const norfolk = await pixelOf(t.page, ...NORFOLK);
    await t.page.mouse("mouseMoved", norfolk.x, norfolk.y, { button: "none", clickCount: 0 });
    await t.page.waitFor(`window.__vote.state().hoveredCode === "E58000001"`, { what: "hovering the greyed-out Norfolk" });
    assert.equal(await t.page.evaluate(`window.__vote.map.getFeatureState({ source: "areas", id: "E58000001" }).hover === true`), true,
      "it gets the hover border");
    let text = await detailsText(t.page);
    assert.ok(text.includes("Norfolk Division ED") && text.includes("Median price: £304,500"), text);
    assert.ok(text.includes("Outside the price limit: its median £304,500 is above £280,000"), text);

    await t.page.click(norfolk.x, norfolk.y);
    await t.page.waitFor(`window.__vote.state().selectedCode === "E58000001"`, { what: "Norfolk selected" });
    assert.equal(await t.page.evaluate(`window.__vote.map.getFeatureState({ source: "areas", id: "E58000001" }).selected === true`), true);

    await setSlider(t.page, 310_000);                         // no limit: still selected, and nothing to explain any more
    await t.page.waitFor(`window.__vote.state().maxPrice === null`);
    assert.equal((await state(t.page)).selectedCode, "E58000001", "moving the slider does not drop the selection");
    assert.ok(!(await detailsText(t.page)).includes("Outside the price limit"), await detailsText(t.page));
    await setSlider(t.page, 260_000);                         // greyed out again: still selected, and the reason is back
    await t.page.waitFor(`window.__vote.state().maxPrice === 260000`);
    assert.equal((await state(t.page)).selectedCode, "E58000001");
    assert.ok((await detailsText(t.page)).includes("its median £304,500 is above £260,000"), await detailsText(t.page));

    const suffolk = await pixelOf(t.page, ...SUFFOLK);        // an area inside the limit says nothing of the kind
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await t.page.click(suffolk.x, suffolk.y);
    await t.page.waitFor(`window.__vote.state().selectedCode === "E58000002"`, { what: "Suffolk selected" });
    assert.ok(!(await detailsText(t.page)).includes("Outside the price limit"), await detailsText(t.page));
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: an area with no median is greyed out too, and says that is why", { timeout: 180_000 }, async () => {
  const t = await open();
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards" });
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    await setSlider(t.page, 210_000);                         // the fixture's one priced ward is £210,000: the range is 210,000 to 220,000
    await t.page.waitFor(`window.__vote.state().maxPrice === 210000`);
    await frame(t.page, -0.55, 51.35, 0.2, 51.9);
    await settled(t.page);
    const lincoln = await pixelOf(t.page, 0.0, 51.5);          // Abbey (Lincoln): too few sales for a median
    await t.page.click(lincoln.x, lincoln.y);
    await t.page.waitFor(`window.__vote.state().selectedCode === "E05000002"`, { what: "the ward with no median" });
    const text = await detailsText(t.page);
    assert.ok(text.includes("Abbey") && text.includes("Lincoln"), text);
    assert.ok(text.includes("Outside the price limit: it has no median price"), text);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: choosing a ruled-out area from the search says why it is empty, and still shows its figures", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await t.page.evaluate(`document.getElementById("search").focus()`);
    await t.page.type("norfolk");
    await t.page.waitFor(`document.querySelector("#search-results [role=option]")`, { what: "a search result" });
    await t.page.press("ArrowDown");
    await t.page.press("Enter");
    await t.page.waitFor(`window.__vote.state().selectedCode === "E58000001"`, { what: "Norfolk chosen" });
    const status = await page_text(t.page, "status");
    assert.ok(status.includes("outside the price limit") && status.includes("£304,500") && status.includes("£280,000"), status);
    assert.ok((await detailsText(t.page)).includes("Median price: £304,500"));
  } finally { await t.done(); }
});

test("price slider: the limit only filters the price view, and is still there when you come back to it", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    await choose(t.page, "layer", "party");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), [18, 182, 207], "the winners view is not filtered: Norfolk is Reform's colour (#12B6CF)");
    assert.deepEqual(await legend(t.page), ["Reform UK (1)", "No election here (1)"]);
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    assert.equal(await maxPrice(t.page), 280_000);
    assert.deepEqual(await paintedAt(t.page, ...NORFOLK), DISABLED);
    assert.equal((await sliderInfo(t.page)).value, 280_000);
  } finally { await t.done(); }
});

test("price slider: it can be used from the keyboard and is labelled for a screen reader", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    const labelled = await t.page.evaluate(`(() => { const s = document.getElementById("price-limit");
      return [s.type, s.labels.length > 0 || s.hasAttribute("aria-label"), document.getElementById("price-limit-number").labels.length > 0,
              document.getElementById("price-limit-summary").getAttribute("aria-live")]; })()`);
    assert.deepEqual(labelled, ["range", true, true, "polite"]);
    await t.page.evaluate(`document.getElementById("price-limit").focus()`);
    await t.page.press("ArrowLeft");
    await t.page.waitFor(`window.__vote.state().maxPrice === 300000`, { what: "one step down from the top with the arrow key" });
    assert.equal((await sliderInfo(t.page)).value, 300_000);
  } finally { await t.done(); }
});

const medianCounts = (file, limit) => {                       // plain arithmetic on the data file, independent of the page
  const medians = JSON.parse(readFileSync(path.join(SITE, "data", file), "utf8")).features
    .map((f) => f.properties.price?.median).filter((m) => typeof m === "number");
  return { priced: medians.length, shown: medians.filter((m) => m <= limit).length };
};

test("the real data: the price slider keeps exactly the constituencies at or below the typed price", REAL, async () => {
  const want = medianCounts("constituencies.geojson", 300_000);
  const t = await open({ real: true });
  try {
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    const before = await sliderInfo(t.page);
    assert.equal(before.text, `No limit: all ${want.priced} priced areas`);
    await typeLimit(t.page, "300k");
    await t.page.waitFor(`window.__vote.state().maxPrice === 300000`);
    assert.equal((await sliderInfo(t.page)).text, `Up to £300,000: ${want.shown} of ${want.priced} priced areas`);
    const entries = await legend(t.page);
    assert.equal(sumOfCounts(entries), want.shown, `the legend counts only the areas still shown: ${entries.join(" | ")}`);
    assert.ok(entries.length < 8 && !entries.some((e) => /No price data|Too few/.test(e)), entries.join(" | "));
    assert.ok(want.shown > 0 && want.shown < want.priced, "the typed price really splits the areas");
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("the real data: the price slider on all the wards is quick and counts agree with the file", REAL, async () => {
  const want = medianCounts("wards.geojson", 250_000);
  const t = await open({ real: true });
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards", timeout: 120_000 });
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    const started = Date.now();
    await typeLimit(t.page, "250000");
    await t.page.waitFor(`window.__vote.state().maxPrice === 250000`);
    await settled(t.page);
    const seconds = (Date.now() - started) / 1000;
    assert.equal((await sliderInfo(t.page)).text, `Up to £250,000: ${want.shown} of ${want.priced} priced areas`);
    assert.equal(sumOfCounts(await legend(t.page)), want.shown);
    assert.ok(seconds < 10, `filtering all the wards took ${seconds}s`);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("price slider: nothing is filtered out of any layer; the fill is repainted for the limit and every area keeps its outline and border", { timeout: 180_000 }, async () => {
  const t = await openDivisionPrices();
  try {
    const filters = () => t.page.evaluate(`["fill", "outline", "highlight"].map((id) => window.__vote.map.getFilter(id) ?? null)`);
    const fillPaint = () => t.page.evaluate(`window.__vote.map.getPaintProperty("fill", "fill-color")`);
    assert.deepEqual(await filters(), [null, null, null], "no limit: nothing is filtered");
    assert.deepEqual(await fillPaint(), ["get", "fill_price_light"]);
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    assert.deepEqual(await filters(), [null, null, null], "every layer still holds every area, so a greyed-out one keeps its outline and its hover border");
    const paint = await fillPaint();
    assert.equal(paint[0], "case");
    assert.deepEqual(paint[2], ["get", "fill_price_light"]);
    assert.equal(paint[3], "#ffffff");
    await t.page.colourScheme("dark");                        // the disabled colour follows the theme
    await t.page.waitFor(`window.__vote.state().theme === "dark"`);
    assert.equal((await fillPaint())[3], "#222221");
    assert.deepEqual((await fillPaint())[2], ["get", "fill_price_dark"]);
    await choose(t.page, "layer", "party");                   // the limit is not applied to the other views
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Winning party"`);
    assert.deepEqual(await filters(), [null, null, null]);
    assert.deepEqual(await fillPaint(), ["get", "fill_party_dark"]);
  } finally { await t.done(); }
});


// ---------- the county outlines behind the county divisions ----------
const WHITE = [255, 255, 255];                          // the light theme's fill for an area with no shape of its own to show
const KENT = [-0.35, 51.75];                            // in the fixture, a county with no divisions: only its outline draws it
const ESSEX = [0.0, 51.75];
const MAP_BACKGROUND = [252, 252, 251];                 // #fcfcfb
const contextVisible = (page) => page.evaluate(`window.__vote.map.getLayoutProperty("context-fill", "visibility")`);

async function openDivisions(options = {}) {
  const t = await open(options);
  await choose(t.page, "view", "local");
  await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards" });
  return t;
}
async function toDivisions(t) {
  await choose(t.page, "localSet", "divisions");
  await t.page.waitFor(`window.__vote.state().dataset === "divisions"`, { what: "divisions" });
  await frame(t.page, -0.55, 51.35, 0.2, 51.9);
}
const outlineDrawn = (page) => page.waitFor(`window.__vote.map.querySourceFeatures("context").length > 0`, { what: "the county outlines" });

test("county divisions: the rest of the UK is drawn as white outlines under the divisions, and only in this view", { timeout: 180_000 }, async () => {
  const t = await openDivisions();
  try {
    await frame(t.page, -0.55, 51.35, 0.2, 51.9);
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), MAP_BACKGROUND, "district wards: no outlines behind them");
    assert.equal(await contextVisible(t.page), "none");
    assert.ok(!t.server.requests.includes("/data/counties.geojson"), "the outlines are not fetched until they are needed");

    await toDivisions(t);
    await outlineDrawn(t.page);
    assert.equal(await contextVisible(t.page), "visible");
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), WHITE, "Essex has no county divisions: a white area with an outline");
    assert.deepEqual(await paintedAt(t.page, ...KENT), WHITE);
    assert.deepEqual(await paintedAt(t.page, -0.35, 51.5), [18, 182, 207], "a division is drawn over its county: Reform's colour (#12B6CF)");
    assert.deepEqual(await paintedAt(t.page, 0.0, 51.5), [225, 224, 217], "a division with no election: the usual no-data grey, over the white");
    const order = await t.page.evaluate(`window.__vote.map.getStyle().layers.map((l) => l.id)`);
    assert.deepEqual(order, ["background", "context-fill", "context-outline", "fill", "outline", "highlight"], "outlines sit under everything else");
    assert.equal(await t.page.evaluate(`window.__vote.map.getPaintProperty("context-outline", "line-color")`), "#898781");

    await choose(t.page, "localSet", "wards");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`);
    assert.equal(await contextVisible(t.page), "none");
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), MAP_BACKGROUND);
    await toDivisions(t);                                      // and back again, without fetching the outlines a second time
    assert.equal(await contextVisible(t.page), "visible");
    assert.equal(t.server.requests.filter((r) => r === "/data/counties.geojson").length, 1);
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("county divisions: the outlines follow the theme and are not something you can point at", { timeout: 180_000 }, async () => {
  const t = await openDivisions();
  try {
    await toDivisions(t);
    await outlineDrawn(t.page);
    await t.page.colourScheme("dark");
    await t.page.waitFor(`window.__vote.state().theme === "dark"`);
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), [34, 34, 33], "dark theme: the quiet dark #222221");
    assert.equal(await t.page.evaluate(`window.__vote.map.getPaintProperty("context-outline", "line-color")`), "#5c5b56");
    await t.page.colourScheme("light");
    await t.page.waitFor(`window.__vote.state().theme === "light"`);
    const essex = await pixelOf(t.page, ...ESSEX);
    await t.page.click(essex.x, essex.y);
    assert.equal((await state(t.page)).selectedCode, null, "an outline is not selectable");
    assert.ok((await detailsText(t.page)).includes("Move over an area"), await detailsText(t.page));
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("county divisions: the price slider leaves the outlines white, and the legend says what white means", { timeout: 180_000 }, async () => {
  const t = await openDivisions();
  try {
    await toDivisions(t);
    await outlineDrawn(t.page);
    assert.ok((await page_text(t.page, "legend-note")).includes("White areas have no county divisions"), await page_text(t.page, "legend-note"));
    await choose(t.page, "layer", "price");
    await t.page.waitFor(`document.getElementById("legend-title").textContent === "Median house price"`);
    await setSlider(t.page, 280_000);
    await t.page.waitFor(`window.__vote.state().maxPrice === 280000`);
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), WHITE);
    assert.ok((await page_text(t.page, "legend-note")).includes("White areas have no county divisions"));
    await choose(t.page, "localSet", "wards");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`);
    assert.ok(!(await page_text(t.page, "legend-note")).includes("no county divisions"), "wards cover the whole UK: nothing to explain");
  } finally { await t.done(); }
});

test("county divisions: if the outlines cannot be loaded the divisions still work and the reader is told", { timeout: 180_000 }, async () => {
  const t = await openDivisions({ failPaths: ["/data/counties.geojson"] });
  try {
    await toDivisions(t);
    await t.page.waitFor(`document.getElementById("status").textContent.includes("outline")`, { what: "a message about the outlines" });
    assert.ok((await page_text(t.page, "status")).includes("county outlines"), await page_text(t.page, "status"));
    assert.deepEqual(await paintedAt(t.page, -0.35, 51.5), [18, 182, 207], "the divisions are drawn as usual");
    assert.equal(await t.page.evaluate(`document.getElementById("status").getAttribute("role")`, ), "status", "not an alarm: the page works");
    assert.deepEqual(t.page.problems.filter((p) => !p.includes("Failed to load resource")), []);
  } finally { await t.done(); }
});

test("the real data: in the county divisions view Scotland, Wales and the unitary areas are white outlines, not blank map", REAL, async () => {
  const t = await open({ real: true });
  try {
    await choose(t.page, "view", "local");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`, { what: "wards", timeout: 120_000 });
    await choose(t.page, "localSet", "divisions");
    await t.page.waitFor(`window.__vote.state().dataset === "divisions"`, { what: "divisions", timeout: 120_000 });
    await t.page.waitFor(`window.__vote.map.querySourceFeatures("context").length > 0`, { what: "the county outlines", timeout: 60_000 });
    await frame(t.page, -3.6, 55.8, -2.9, 56.1);               // around Edinburgh: no county divisions anywhere in Scotland
    assert.deepEqual(await paintedAt(t.page, -3.19, 55.95), WHITE, "Edinburgh: a white area with an outline");
    await frame(t.page, 0.8, 52.4, 1.2, 52.8);                 // Norfolk: its divisions are drawn over the outline
    const norfolk = await paintedAt(t.page, 1.0, 52.65);
    assert.notDeepEqual(norfolk, WHITE, `a Norfolk division is coloured, not white: ${norfolk}`);
    const outlines = JSON.parse(readFileSync(path.join(SITE, "data", "counties.geojson"), "utf8")).features;
    assert.equal(outlines.length, 207, "every county and unitary authority in Great Britain: England 153, Scotland 32, Wales 22");
    assert.ok(outlines.every((f) => /^[ESW]/.test(f.properties.code)), "none from Northern Ireland");
    assert.ok(outlines.every((f) => Object.keys(f.properties).sort().join() === "code,name"));
    assert.deepEqual(t.page.problems, []);
  } finally { await t.done(); }
});

test("county divisions: after a failed load of the outlines, choosing the divisions again tries again", { timeout: 180_000 }, async () => {
  const t = await openDivisions({ failOncePaths: ["/data/counties.geojson"] });
  try {
    await toDivisions(t);
    await t.page.waitFor(`document.getElementById("status").textContent.includes("county outlines")`, { what: "the failure message" });
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), MAP_BACKGROUND, "no outlines yet");
    await choose(t.page, "localSet", "wards");
    await t.page.waitFor(`window.__vote.state().dataset === "wards"`);
    await toDivisions(t);
    await outlineDrawn(t.page);
    assert.deepEqual(await paintedAt(t.page, ...ESSEX), WHITE, "the second attempt worked");
    assert.equal(t.server.requests.filter((r) => r === "/data/counties.geojson").length, 2);
  } finally { await t.done(); }
});
