// Price classes, colours and legend labels for the house-price layer.
// Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { PRICE_RAMPS, legendEntries, priceClass, priceColour } from "./priceScale.mjs";

// Both ramps were generated in OKLCH (hue 295) and passed the dataviz validator (--ordinal) on 2026-11-14:
// light on surface #fcfcfb (light end 2.07:1), dark on #1a1a19 (2.24:1). Pinned here so nobody "tweaks" them.
const LIGHT = ["#b8a8ee", "#a48fe1", "#9076d4", "#7c5ec2", "#6849ab", "#553494", "#42227a", "#30145c"];
const DARK = ["#5b4590", "#6f57ab", "#8469c7", "#997fde", "#ae96f1", "#c2b1f8", "#d6cdf8", "#ece8fe"];

test("the ramps are exactly the validated ones", () => {
  assert.deepEqual(PRICE_RAMPS.light, LIGHT);
  assert.deepEqual(PRICE_RAMPS.dark, DARK);
});

test("a price falls in the class whose lower edge it meets, so an exact edge goes UP", () => {
  const cases = [
    [0, 0], [1, 0], [149_999, 0], [150_000, 1], [199_999, 1], [200_000, 2], [249_999, 2], [250_000, 3],
    [299_999, 3], [300_000, 4], [399_999, 4], [400_000, 5], [499_999, 5], [500_000, 6], [749_999, 6],
    [750_000, 7], [2_225_000, 7],
  ];
  for (const [price, expected] of cases) assert.equal(priceClass(price), expected, `£${price}`);
});

test("missing, non-numeric, negative or non-finite prices have no class (never silently class 0)", () => {
  for (const bad of [null, undefined, NaN, Infinity, -Infinity, -1, "250000", "", {}, [], true]) {
    assert.equal(priceClass(bad), null, String(bad));
  }
});

test("the colour comes from the right ramp for the theme, and a missing price has no colour", () => {
  assert.equal(priceColour(120_000, "light"), LIGHT[0]);
  assert.equal(priceColour(260_000, "light"), LIGHT[3]);
  assert.equal(priceColour(800_000, "light"), LIGHT[7]);
  assert.equal(priceColour(120_000, "dark"), DARK[0]);
  assert.equal(priceColour(800_000, "dark"), DARK[7]);
  assert.equal(priceColour(null, "light"), null);
  assert.throws(() => priceColour(260_000, "sepia"), /theme/);
});

test("the legend lists all eight classes in order with readable labels and the theme's colours", () => {
  const legend = legendEntries("light");
  assert.deepEqual(legend.map((e) => e.label), [
    "Under £150k", "£150k to £200k", "£200k to £250k", "£250k to £300k",
    "£300k to £400k", "£400k to £500k", "£500k to £750k", "£750k and over",
  ]);
  assert.deepEqual(legend.map((e) => e.colour), LIGHT);
  assert.deepEqual(legendEntries("dark").map((e) => e.colour), DARK);
  assert.throws(() => legendEntries("sepia"), /theme/);
});

test("legend entries and the ramp objects cannot be mutated by callers", () => {
  legendEntries("light")[0].colour = "#000000";
  assert.equal(legendEntries("light")[0].colour, LIGHT[0]);
  assert.throws(() => { PRICE_RAMPS.light[0] = "#000000"; }, TypeError);
  assert.equal(PRICE_RAMPS.light[0], LIGHT[0]);
  assert.throws(() => { PRICE_RAMPS.light = ["#000000"]; }, TypeError);     // the whole ramp cannot be swapped either
  assert.throws(() => { PRICE_RAMPS.sepia = ["#000000"]; }, TypeError);     // nor a new theme added
  assert.deepEqual(PRICE_RAMPS.light, LIGHT);
});
