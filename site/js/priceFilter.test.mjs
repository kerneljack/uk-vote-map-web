// The house-price slider's logic. Pure: areas and numbers in, numbers and words out. Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { STEP, MEDIAN_NONE, isShown, limitFillExpression, outsideLimitReason, limitFromSlider, limitSummary, medianForFilter, parsePrice, sliderBounds, sliderFromLimit }
  from "./priceFilter.mjs";

const price = (median, count = 20) => ({ properties: { price: { median, count } } });
const areas = [price(152_000), price(480_000), price(97_500), price(null, 3), { properties: { price: null } }];

test("the slider runs from the cheapest median rounded down to the dearest rounded up, in £10,000 steps", () => {
  assert.equal(STEP, 10_000);
  assert.deepEqual(sliderBounds(areas), { min: 90_000, max: 480_000, step: 10_000 });
  assert.deepEqual(sliderBounds([price(100_000), price(250_000)]), { min: 100_000, max: 250_000, step: 10_000 });
  assert.deepEqual(sliderBounds([price(100_001)]), { min: 100_000, max: 110_000, step: 10_000 });
});

test("a single price (or all the same) still gives a slider that can move", () => {
  const b = sliderBounds([price(150_000), price(150_000)]);
  assert.ok(b.max > b.min, JSON.stringify(b));
  assert.deepEqual(b, { min: 150_000, max: 160_000, step: 10_000 });
});

test("with no priced area there is no slider", () => {
  assert.equal(sliderBounds([price(null), { properties: { price: null } }]), null);
  assert.equal(sliderBounds([]), null);
});

test("only real medians count: a median of 0 is a price, null is not, and junk is ignored", () => {
  assert.equal(sliderBounds([price(0), price(95_000)]).min, 0);
  assert.deepEqual(sliderBounds([price(NaN), price(Infinity), price("500000"), price(120_000)]), { min: 120_000, max: 130_000, step: 10_000 });
});

test("the top of the slider means no limit, and anything below it is a limit", () => {
  const b = { min: 90_000, max: 480_000, step: 10_000 };
  assert.equal(limitFromSlider(480_000, b), null);
  assert.equal(limitFromSlider(500_000, b), null);
  assert.equal(limitFromSlider(470_000, b), 470_000);
  assert.equal(limitFromSlider(90_000, b), 90_000);
});

test("a limit is shown on the slider at its own position, no limit at the top, and out-of-range values are held inside", () => {
  const b = { min: 90_000, max: 480_000, step: 10_000 };
  assert.equal(sliderFromLimit(null, b), 480_000);
  assert.equal(sliderFromLimit(200_000, b), 200_000);
  assert.equal(sliderFromLimit(10_000, b), 90_000);
  assert.equal(sliderFromLimit(900_000, b), 480_000);
});

test("a price is shown if its median is at or below the limit; with no limit everything is shown, priced or not", () => {
  assert.equal(isShown({ median: 200_000, count: 12 }, 200_000), true, "at the limit counts");
  assert.equal(isShown({ median: 200_001, count: 12 }, 200_000), false);
  assert.equal(isShown({ median: 150_000, count: 12 }, 200_000), true);
  assert.equal(isShown({ median: 0, count: 12 }, 0), true);
  assert.equal(isShown({ median: 200_000, count: 12 }, null), true);
  assert.equal(isShown({ median: null, count: 3 }, null), true, "no limit: nothing is filtered out");
  assert.equal(isShown(null, null), true);
});

test("with a limit set, areas with too few sales or no price data are hidden, not shown as 'cheap'", () => {
  assert.equal(isShown({ median: null, count: 3 }, 200_000), false);
  assert.equal(isShown(null, 200_000), false);
  assert.equal(isShown(undefined, 200_000), false);
  assert.equal(isShown({ median: NaN, count: 3 }, 200_000), false);
  assert.equal(isShown({ median: "100000", count: 3 }, 200_000), false, "a text number is not a median");
});

test("the map filter value of an area is its median, or a sentinel that can never pass a limit", () => {
  assert.equal(medianForFilter({ median: 155_000, count: 3 }), 155_000);
  assert.equal(medianForFilter({ median: 0, count: 3 }), 0);
  assert.equal(medianForFilter({ median: null, count: 3 }), MEDIAN_NONE);
  assert.equal(medianForFilter(null), MEDIAN_NONE);
  assert.ok(MEDIAN_NONE < 0);
});

test("typed prices: plain, with commas and a pound sign, and the k and m shorthands", () => {
  assert.equal(parsePrice("200000"), 200_000);
  assert.equal(parsePrice("200,000"), 200_000);
  assert.equal(parsePrice("£200,000"), 200_000);
  assert.equal(parsePrice(" £ 200 000 "), 200_000);
  assert.equal(parsePrice("200K"), 200_000);
  assert.equal(parsePrice("200k"), 200_000);
  assert.equal(parsePrice("£1.5m"), 1_500_000);
  assert.equal(parsePrice("1.25M"), 1_250_000);
  assert.equal(parsePrice("0"), 0);
});

test("an empty box means no limit and anything unreadable is NaN, never a guess", () => {
  assert.equal(parsePrice(""), null);
  assert.equal(parsePrice("   "), null);
  for (const bad of ["abc", "-5", "-200k", "1e5", "200kk", "k", "2 0 0x", "NaN", "Infinity", "200,00,0.5.1", "£", "0x10"]) {
    assert.ok(Number.isNaN(parsePrice(bad)), `${bad} should be unreadable`);
  }
  assert.ok(Number.isNaN(parsePrice(null)));
  assert.ok(Number.isNaN(parsePrice(undefined)));
  assert.ok(Number.isNaN(parsePrice(200_000)), "only text is parsed");
});

test("the summary says how many of the priced areas are shown, and that unpriced areas are hidden", () => {
  assert.equal(limitSummary(areas, null), "No limit: all 3 priced areas");
  assert.equal(limitSummary(areas, 200_000), "Up to £200,000: 2 of 3 priced areas");
  assert.equal(limitSummary(areas, 480_000), "Up to £480,000: 3 of 3 priced areas");
  assert.equal(limitSummary(areas, 90_000), "Up to £90,000: 0 of 3 priced areas");
  assert.equal(limitSummary([price(100_000)], null), "No limit: all 1 priced area");
  assert.equal(limitSummary([price(100_000)], 100_000), "Up to £100,000: 1 of 1 priced area");
});

test("the summary counts a median at the limit as shown", () => {
  assert.equal(limitSummary([price(200_000), price(200_001)], 200_000), "Up to £200,000: 1 of 2 priced areas");
});

test("the slider's top is the dearest median rounded UP to a step, so the dearest area is always inside the range", () => {
  assert.deepEqual(sliderBounds([price(100_000), price(255_000)]), { min: 100_000, max: 260_000, step: 10_000 });
  assert.equal(sliderBounds([price(100_000), price(250_001)]).max, 260_000);
});

test("only a real median reaches the map filter: NaN, text, negatives and infinity all become the sentinel", () => {
  for (const bad of [NaN, "100000", -5, Infinity, undefined, null]) {
    assert.equal(medianForFilter({ median: bad, count: 5 }), MEDIAN_NONE, String(bad));
  }
});

test("a typed price is a whole number of pounds, whatever the shorthand", () => {
  assert.equal(parsePrice("1.5004k"), 1500);
  assert.equal(parsePrice("1.5006k"), 1501);
  assert.equal(Number.isInteger(parsePrice("0.3333m")), true);
});

test("with no limit the fill is exactly the usual one", () => {
  const base = ["get", "fill_price_light"];
  assert.equal(limitFillExpression(base, null, "#ffffff"), base);
});

test("with a limit, areas whose median is between 0 and the limit keep their colour and every other area gets the disabled colour", () => {
  const base = ["get", "fill_price_light"];
  assert.deepEqual(limitFillExpression(base, 280_000, "#ffffff"),
    ["case", ["all", [">=", ["get", "median"], 0], ["<=", ["get", "median"], 280_000]], base, "#ffffff"]);
  assert.deepEqual(limitFillExpression(base, 0, "#222221")[1][2], ["<=", ["get", "median"], 0], "a limit of 0 is a limit, not no limit");
});

test("the disabled colour and the limit are taken as given, so a different theme gets a different colour", () => {
  const base = ["get", "fill_price_dark"];
  assert.equal(limitFillExpression(base, 100_000, "#222221")[3], "#222221");
});

test("the reason an area is greyed out: its median is above the limit, or it has no median to compare", () => {
  assert.equal(outsideLimitReason({ median: 304_500, count: 12 }, 280_000), "its median £304,500 is above £280,000");
  assert.equal(outsideLimitReason({ median: 280_001, count: 12 }, 280_000), "its median £280,001 is above £280,000");
  assert.equal(outsideLimitReason({ median: null, count: 3 }, 280_000), "it has no median price");
  assert.equal(outsideLimitReason(null, 280_000), "it has no median price");
  assert.equal(outsideLimitReason(undefined, 280_000), "it has no median price");
  assert.equal(outsideLimitReason({ median: NaN, count: 3 }, 280_000), "it has no median price");
});

test("an area inside the limit, or any area when there is no limit, has no reason", () => {
  assert.equal(outsideLimitReason({ median: 280_000, count: 12 }, 280_000), null, "at the limit is inside");
  assert.equal(outsideLimitReason({ median: 100_000, count: 12 }, 280_000), null);
  assert.equal(outsideLimitReason({ median: 900_000, count: 12 }, null), null);
  assert.equal(outsideLimitReason(null, null), null);
  assert.equal(outsideLimitReason({ median: null, count: 3 }, null), null);
});
