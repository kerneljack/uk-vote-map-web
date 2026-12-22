// Geometry bounds and the two legends. Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { bounds } from "./geometry.mjs";
import { partyLegend, priceLegendWithCounts } from "./legend.mjs";

const square = (e, n, s) => [[e, n], [e + s, n], [e + s, n + s], [e, n + s], [e, n]];

test("bounds are [[west, south], [east, north]] over every vertex of a polygon", () => {
  const polygon = { type: "Polygon", coordinates: [[[-1.2, 51.0], [-0.8, 51.3], [-0.5, 50.9], [-1.2, 51.0]]] };
  assert.deepEqual(bounds(polygon), [[-1.2, 50.9], [-0.5, 51.3]]);
});

test("bounds cover every part of a multipolygon, including far-apart islands, and ignore holes' extent", () => {
  const multi = { type: "MultiPolygon", coordinates: [
    [square(-6.0, 58.0, 0.5), square(-5.9, 58.1, 0.1)],       // outer ring plus a hole inside it
    [square(-1.4, 60.4, 0.2)],                                  // Shetland
  ] };
  assert.deepEqual(bounds(multi), [[-6.0, 58.0], [-1.2, 60.6]]);
});

test("bounds of a single-point polygon or negative-only coordinates are still right", () => {
  assert.deepEqual(bounds({ type: "Polygon", coordinates: [[[-3, 54], [-3, 54], [-3, 54]]] }), [[-3, 54], [-3, 54]]);
  assert.deepEqual(bounds({ type: "Polygon", coordinates: [[[-8, 49], [-7, 50], [-9, 48]]] }), [[-9, 48], [-7, 50]]);
});

test("GeoJSON allows a third (altitude) number in a position: it is accepted and ignored", () => {
  const withAltitude = { type: "Polygon", coordinates: [[[-1, 50, 120], [-1, 51, 80], [0, 51, 5], [-1, 50, 120]]] };
  assert.deepEqual(bounds(withAltitude), [[-1, 50], [0, 51]]);
  assert.throws(() => bounds({ type: "Polygon", coordinates: [[[-1, 50, NaN], [0, 51, 0]]] }), /coordinates/);
});

test("geometry that is not a polygon, or has no coordinates, is an error rather than an empty box", () => {
  assert.throws(() => bounds({ type: "Point", coordinates: [0, 0] }), /geometry/);
  assert.throws(() => bounds({ type: "Polygon", coordinates: [] }), /coordinates/);
  assert.throws(() => bounds({ type: "MultiPolygon", coordinates: [[]] }), /coordinates/);
  assert.throws(() => bounds(null), /geometry/);
  assert.throws(() => bounds({ type: "Polygon", coordinates: [[["x", 1], [2, 3]]] }), /coordinates/);
});

const feat = (election, price = null) => ({ properties: { code: "X", name: "X", election, price } });
const won = (winner, colour = "#123456") => ({ status: "won", winner, colour, margin_votes: 1, margin_pct: 1 });
const META = { party_colours: { Labour: "#E4003B", Conservative: "#0087DC", "Green Party": "#02A95B" },
               other_colour: "#6D6D6D", no_result_colour: "#BDBDBD" };

test("the party legend counts areas per winner, most first, using the meta colours (not the tinted ones)", () => {
  const features = [feat(won("Labour", "#F8BFCE")), feat(won("Labour", "#E4003B")), feat(won("Conservative")),
                    feat(won("Green Party")), feat(won("Labour"))];
  assert.deepEqual(partyLegend(features, META), [
    { label: "Labour", colour: "#E4003B", count: 3 },
    { label: "Conservative", colour: "#0087DC", count: 1 },
    { label: "Green Party", colour: "#02A95B", count: 1 },
  ]);
});

test("independents, the Speaker, unknown parties, splits, ties and areas with no election each get an honest entry", () => {
  const features = [
    feat(won("Independent")), feat(won("Speaker")), feat(won("Monster Raving Loony")),
    feat({ status: "split", winner: null, colour: "#BDBDBD", seats: {} }),
    feat({ status: "tie", winner: null, colour: "#BDBDBD" }),
    feat(null), feat(null), feat(null),
  ];
  const legend = partyLegend(features, META);
  const byLabel = Object.fromEntries(legend.map((e) => [e.label, e]));
  assert.deepEqual(byLabel["No election here"], { label: "No election here", colour: null, count: 3 });
  assert.deepEqual(byLabel["Independent"], { label: "Independent", colour: "#6D6D6D", count: 1 });
  assert.deepEqual(byLabel["Speaker"], { label: "Speaker", colour: "#6D6D6D", count: 1 });
  assert.deepEqual(byLabel["Monster Raving Loony"], { label: "Monster Raving Loony", colour: "#6D6D6D", count: 1 });
  assert.deepEqual(byLabel["No clear winner"], { label: "No clear winner", colour: "#BDBDBD", count: 2 });
  assert.equal(legend[0].label, "No election here");                  // the biggest group is listed first
});

test("equal counts are listed in name order, with the no-data entries last among equals", () => {
  // "Zed Party" sorts AFTER "No election here" alphabetically, so only the rule can put it first
  const features = [feat(won("Labour")), feat(won("Conservative")), feat(won("Zed Party")), feat(null),
                    feat({ status: "split", winner: null, colour: "#BDBDBD", seats: {} })];
  assert.deepEqual(partyLegend(features, META).map((e) => e.label),
    ["Conservative", "Labour", "Zed Party", "No clear winner", "No election here"]);
});

test("a legend for no features is empty", () => {
  assert.deepEqual(partyLegend([], META), []);
});

test("the price legend lists all eight classes with the theme's colours and a count each, then the no-data entries", () => {
  const features = [
    feat(null, { median: 120_000, count: 20 }), feat(null, { median: 149_999, count: 20 }),
    feat(null, { median: 150_000, count: 20 }), feat(null, { median: 800_000, count: 20 }),
    feat(null, { median: null, count: 3 }), feat(null, null), feat(null, null),
  ];
  const legend = priceLegendWithCounts(features, "light");
  assert.equal(legend.length, 10);
  assert.deepEqual(legend.slice(0, 3), [
    { label: "Under £150k", colour: "#b8a8ee", count: 2 },
    { label: "£150k to £200k", colour: "#a48fe1", count: 1 },
    { label: "£200k to £250k", colour: "#9076d4", count: 0 },
  ]);
  assert.deepEqual(legend[7], { label: "£750k and over", colour: "#30145c", count: 1 });
  assert.deepEqual(legend[8], { label: "Too few sales for a median", colour: null, count: 1 });
  assert.deepEqual(legend[9], { label: "No price data", colour: null, count: 2 });
  assert.equal(priceLegendWithCounts(features, "dark")[0].colour, "#5b4590");
});

// ---- vote-share legend ----
import { shareLegend, shareNote } from "./legend.mjs";

const area = (election) => ({ properties: { election } });
const shareMeta = { party_colours: { Labour: "#E4003B" }, other_colour: "#6D6D6D", no_result_colour: "#BDBDBD" };
const votes = (v) => ({ status: "won", votes: v, total: Object.values(v).reduce((a, b) => a + b, 0) });

test("the share legend has five bands from 0 to the party's highest share, with how many areas fall in each", () => {
  const areas = [area(votes({ Labour: 50, X: 50 })),     // 50%  (the maximum: top band)
    area(votes({ Labour: 10, X: 90 })),                  // 10%  band 1 (10..20)
    area(votes({ Labour: 12, X: 88 })),                  // 12%  band 1
    area(votes({ Labour: 0, X: 100 })),                  // 0%   band 0
    area(votes({ Labour: 25, X: 75 }))];                 // 25%  band 2
  const entries = shareLegend(areas, "Labour", shareMeta, "light");

  assert.deepEqual(entries.slice(0, 5).map((e) => [e.label, e.count]),
    [["0% to 10%", 1], ["10% to 20%", 2], ["20% to 30%", 1], ["30% to 40%", 0], ["40% to 50%", 1]]);
  assert.equal(entries[4].colour, "#E4003B");            // the strongest band is the party's own colour
  assert.equal(entries.slice(0, 5).every((e) => typeof e.colour === "string"), true);
});

test("the share legend uses 1 decimal for a small maximum so the bands stay distinct", () => {
  const areas = [area(votes({ Green: 3, X: 97 })), area(votes({ Green: 1, X: 99 }))];
  const labels = shareLegend(areas, "Green", shareMeta, "light").slice(0, 5).map((e) => e.label);
  assert.deepEqual(labels, ["0.0% to 0.6%", "0.6% to 1.2%", "1.2% to 1.8%", "1.8% to 2.4%", "2.4% to 3.0%"]);
});

test("a party with no colour of its own uses the 'other' colour", () => {
  const entries = shareLegend([area(votes({ Zed: 1, X: 9 }))], "Zed", shareMeta, "light");
  assert.equal(entries[4].colour, "#6D6D6D");
});

test("the three ways an area can have no share are counted separately and have no colour of their own", () => {
  const areas = [area(votes({ Labour: 1, X: 1 })), area(votes({ X: 5 })), area({ status: "won", votes: null, total: null }), area(null), area(null)];
  const entries = shareLegend(areas, "Labour", shareMeta, "light");
  assert.deepEqual(entries.slice(5), [
    { label: "Did not stand", colour: null, count: 1 },
    { label: "No vote figures", colour: null, count: 1 },
    { label: "No election here", colour: null, count: 2 }]);
});

test("every area is counted exactly once", () => {
  const areas = [area(votes({ Labour: 1, X: 1 })), area(votes({ X: 5 })), area(null), area({ votes: null, total: null })];
  const entries = shareLegend(areas, "Labour", shareMeta, "light");
  assert.equal(entries.reduce((n, e) => n + e.count, 0), 4);
});

test("the share note names the party's highest share and, for local elections, says shares are of all votes cast", () => {
  assert.equal(shareNote(60, "general"), "Shaded from 0% to 60%, this party's highest share here. A stronger colour means a bigger share. Grey: no share to show.");
  assert.equal(shareNote(2.4, "general").includes("2.4%"), true);
  const local = shareNote(33.3333, "local");
  assert.ok(local.includes("33%"), local);
  assert.ok(local.includes("all votes cast"), local);
  assert.ok(!shareNote(60, "general").includes("all votes cast"));
});

test("a maximum of exactly 20% is written without decimals, and just under it with one", () => {
  const at20 = shareLegend([area(votes({ Green: 20, X: 80 }))], "Green", shareMeta, "light").slice(0, 5).map((e) => e.label);
  assert.deepEqual(at20, ["0% to 4%", "4% to 8%", "8% to 12%", "12% to 16%", "16% to 20%"]);
  const under = shareLegend([area(votes({ Green: 19, X: 81 }))], "Green", shareMeta, "light")[0].label;
  assert.equal(under, "0.0% to 3.8%");
});

test("a party named like an inherited object property gets the 'other' colour, not a crash", () => {
  const entries = shareLegend([area(votes({ constructor: 1, X: 9 }))], "constructor", shareMeta, "light");
  assert.equal(entries[4].colour, "#6D6D6D");
});

// ---- the price legend with a price limit ----
test("with a limit the price legend counts only the areas still shown and drops the bands and grey rows that are empty", () => {
  const f = (median) => ({ properties: { price: median === undefined ? null : { median, count: median === null ? 3 : 20 }, election: null } });
  const features = [f(120_000), f(160_000), f(190_000), f(260_000), f(900_000), f(null), f(undefined)];
  const legend = priceLegendWithCounts(features, "light", 200_000);

  assert.deepEqual(legend.map((e) => [e.label, e.count]), [["Under £150k", 1], ["£150k to £200k", 2]]);
  assert.equal(legend[0].colour, "#b8a8ee");
});

test("a median exactly at the limit is counted, one pound over is not", () => {
  const f = (median) => ({ properties: { price: { median, count: 20 }, election: null } });
  const legend = priceLegendWithCounts([f(200_000), f(200_001)], "light", 200_000);
  assert.deepEqual(legend.map((e) => [e.label, e.count]), [["£200k to £250k", 1]]);
});

test("with no limit the price legend is exactly what it was: eight bands and the two grey rows, empty ones included", () => {
  const f = (median) => ({ properties: { price: median === undefined ? null : { median, count: 5 } } });
  assert.equal(priceLegendWithCounts([f(100_000), f(null), f(undefined)], "light", null).length, 10);
  assert.equal(priceLegendWithCounts([f(100_000), f(null), f(undefined)], "light").length, 10);
});
