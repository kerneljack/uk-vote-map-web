// Which colour each area gets, and which dataset is shown for the current choices.
// Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { DISABLED, NO_DATA, fillColour } from "./fill.mjs";
import { datasetFor, initialState, update, viewOf } from "./state.mjs";

const area = (election, price) => ({ code: "X", name: "X", election, price });
const labour = { status: "won", winner: "Labour", colour: "#EB406C", margin_votes: 200, margin_pct: 20.0 };

test("the party view paints the precomputed party colour and a neutral colour where there is no election", () => {
  assert.equal(fillColour(area(labour, null), { layer: "party", theme: "light" }), "#EB406C");
  assert.equal(fillColour(area(labour, null), { layer: "party", theme: "dark" }), "#EB406C");   // party colours are fixed
  assert.equal(fillColour(area(null, { median: 300_000, count: 50 }), { layer: "party", theme: "light" }), NO_DATA.light);
  assert.equal(fillColour(area(null, null), { layer: "party", theme: "dark" }), NO_DATA.dark);
});

test("the price view paints the ramp class for the median and ignores the election entirely", () => {
  const priced = area(labour, { median: 260_000, count: 50 });
  assert.equal(fillColour(priced, { layer: "price", theme: "light" }), "#7c5ec2");   // class 3, light ramp
  assert.equal(fillColour(priced, { layer: "price", theme: "dark" }), "#997fde");    // class 3, dark ramp
  assert.equal(fillColour(area(null, { median: 800_000, count: 20 }), { layer: "price", theme: "light" }), "#30145c");
});

test("too few sales or no price data are neutral in the price view, never a ramp colour", () => {
  assert.equal(fillColour(area(labour, { median: null, count: 3 }), { layer: "price", theme: "light" }), NO_DATA.light);
  assert.equal(fillColour(area(labour, null), { layer: "price", theme: "dark" }), NO_DATA.dark);
  assert.equal(fillColour(area(labour, { median: 0, count: 12 }), { layer: "price", theme: "light" }), "#b8a8ee");   // £0 is a real (class 0) number
});

test("the neutral colours are the validated palette's own gridline greys, one per theme", () => {
  assert.deepEqual(NO_DATA, { light: "#e1e0d9", dark: "#383835" });
  assert.throws(() => { NO_DATA.light = "#000000"; }, TypeError);
});

test("unknown layers and themes are errors, and a feature with no properties is an error too", () => {
  assert.throws(() => fillColour(area(labour, null), { layer: "rainbow", theme: "light" }), /layer/);
  assert.throws(() => fillColour(area(labour, null), { layer: "party", theme: "sepia" }), /theme/);
  assert.throws(() => fillColour(null, { layer: "party", theme: "light" }), /^Error: missing feature properties$/);
  assert.throws(() => fillColour(undefined, { layer: "price", theme: "dark" }), /^Error: missing feature properties$/);
});

test("the starting state is the general election, party colours, wards ready for later", () => {
  assert.deepEqual(initialState(), { view: "general", localSet: "wards", layer: "party", party: null, maxPrice: null });
});

test("which dataset is shown depends on the view and, for local elections, on the sub-selection", () => {
  assert.equal(datasetFor({ view: "general", localSet: "wards", layer: "party" }), "constituencies");
  assert.equal(datasetFor({ view: "general", localSet: "divisions", layer: "price" }), "constituencies");
  assert.equal(datasetFor({ view: "local", localSet: "wards", layer: "party" }), "wards");
  assert.equal(datasetFor({ view: "local", localSet: "divisions", layer: "party" }), "divisions");
  assert.equal(viewOf({ view: "general", localSet: "wards", layer: "price" }), "general");
  assert.equal(viewOf({ view: "local", localSet: "wards", layer: "price" }), "local");
});

test("changing one choice keeps the others and returns a new object", () => {
  const start = initialState();
  const next = update(start, { layer: "price" });
  assert.deepEqual(next, { view: "general", localSet: "wards", layer: "price", party: null, maxPrice: null });
  assert.notEqual(next, start);
  assert.deepEqual(start, { view: "general", localSet: "wards", layer: "party", party: null, maxPrice: null });   // the original is untouched
  assert.deepEqual(update(next, { view: "local", localSet: "divisions" }), { view: "local", localSet: "divisions", layer: "price", party: null, maxPrice: null });
});

test("invalid choices are refused so the page can never land in an undefined state", () => {
  assert.throws(() => update(initialState(), { view: "european" }), /view/);
  assert.throws(() => update(initialState(), { localSet: "streets" }), /localSet/);
  assert.throws(() => update(initialState(), { layer: "rainbow" }), /layer/);
  assert.throws(() => update(initialState(), { colour: "red" }), /unknown/);
});

test("areas the price limit rules out are filled white in the light theme and a quiet dark in the dark theme, apart from no-data grey", () => {
  assert.deepEqual(DISABLED, { light: "#ffffff", dark: "#222221" });
  assert.throws(() => { DISABLED.light = "#000000"; }, TypeError);
  for (const theme of ["light", "dark"]) assert.notEqual(DISABLED[theme], NO_DATA[theme], "a ruled-out area must not look like a no-data one");
});
