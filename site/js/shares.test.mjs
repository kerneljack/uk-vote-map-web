import { test } from "node:test";
import assert from "node:assert/strict";
import { BANDS, bandColours, bandEdges, bandOf, partyOptions, partyShare, shareScale } from "./shares.mjs";

const election = (votes, total = Object.values(votes).reduce((a, b) => a + b, 0)) => ({ status: "won", votes, total });

test("a party's share is its votes over every vote cast, with the figures behind it", () => {
  assert.deepEqual(partyShare(election({ Labour: 18_000, Conservative: 32_000 }), "Labour"),
    { kind: "share", pct: 36, votes: 18_000, total: 50_000 });
});

test("a share is not rounded: 1 of 3 is 33.333...%", () => {
  const r = partyShare(election({ A: 1, B: 2 }), "A");
  assert.ok(Math.abs(r.pct - 100 / 3) < 1e-9);
});

test("a party that polled zero votes has a share of 0, which is not the same as not standing", () => {
  assert.deepEqual(partyShare(election({ Labour: 5, Reform: 0 }), "Reform"), { kind: "share", pct: 0, votes: 0, total: 5 });
  assert.deepEqual(partyShare(election({ Labour: 5 }), "Reform"), { kind: "not_stood" });
});

test("no election, no vote figures and an all-zero total are three different kinds of 'no share'", () => {
  assert.deepEqual(partyShare(null, "Labour"), { kind: "no_election" });
  assert.deepEqual(partyShare(undefined, "Labour"), { kind: "no_election" });
  assert.deepEqual(partyShare({ status: "won", votes: null, total: null }, "Labour"), { kind: "no_figures" });
  assert.deepEqual(partyShare({ status: "won" }, "Labour"), { kind: "no_figures" });         // data from an older build
  assert.deepEqual(partyShare(election({ Labour: 0 }, 0), "Labour"), { kind: "no_figures" });
});

test("a party name that is only an inherited object property is not a party", () => {
  assert.deepEqual(partyShare(election({ Labour: 5 }), "constructor"), { kind: "not_stood" });
  assert.deepEqual(partyShare(election({ Labour: 5 }), "toString"), { kind: "not_stood" });
});

test("party options list each party with the number of areas it has a share in, most first, ties by name", () => {
  const areas = [election({ Labour: 5, Conservative: 4, Green: 1 }), election({ Labour: 6, Conservative: 2 }),
    election({ Labour: 6, Conservative: 2 }), null, { status: "won", votes: null, total: null }, election({ Zed: 1, Labour: 1 })];
  assert.deepEqual(partyOptions(areas), [
    { party: "Labour", areas: 4 }, { party: "Conservative", areas: 3 }, { party: "Green", areas: 1 }, { party: "Zed", areas: 1 }]);
});

test("party options are empty when nothing has vote figures", () => {
  assert.deepEqual(partyOptions([null, { votes: null, total: null }]), []);
});

test("the scale runs from 0 to the party's highest share anywhere", () => {
  const areas = [election({ A: 10, B: 90 }), election({ A: 30, B: 70 }), election({ B: 100 }), null];
  assert.equal(shareScale(areas, "A").max, 30);
  assert.equal(shareScale(areas, "B").max, 100);
});

test("a party nobody voted for has a scale maximum of 0 and everything falls in the first band", () => {
  const areas = [election({ A: 0, B: 5 })];
  assert.equal(shareScale(areas, "A").max, 0);
  assert.equal(bandOf(0, 0), 0);
});

test("there are five bands and the edges split 0..max into equal fifths", () => {
  assert.equal(BANDS, 5);
  assert.deepEqual(bandEdges(50), [0, 10, 20, 30, 40, 50]);
});

test("bandOf: an exact edge belongs to the higher band, the maximum to the top band, 0 to the bottom", () => {
  assert.equal(bandOf(0, 50), 0);
  assert.equal(bandOf(9.99, 50), 0);
  assert.equal(bandOf(10, 50), 1);
  assert.equal(bandOf(39.99, 50), 3);
  assert.equal(bandOf(40, 50), 4);
  assert.equal(bandOf(50, 50), 4);
});

test("bandOf never leaves 0..4, even for a share above the maximum or a float just over an edge", () => {
  assert.equal(bandOf(50.0000001, 50), 4);
  assert.equal(bandOf(-1, 50), 0);
});

test("band colours get stronger with the share and the strongest is the party's own colour (light)", () => {
  const colours = bandColours("#E4003B", "light");
  assert.equal(colours.length, 5);
  assert.equal(colours[4], "#E4003B");
  const green = colours.map((c) => parseInt(c.slice(3, 5), 16));          // less white = lower green channel
  for (let i = 1; i < 5; i++) assert.ok(green[i] < green[i - 1], `band ${i} is stronger than band ${i - 1}: ${colours}`);
  assert.equal(new Set(colours).size, 5);
});

test("in dark mode the bands fade towards the dark surface, so a bigger share is brighter", () => {
  const colours = bandColours("#E4003B", "dark");
  assert.equal(colours[4], "#E4003B");
  const red = colours.map((c) => parseInt(c.slice(1, 3), 16));
  for (let i = 1; i < 5; i++) assert.ok(red[i] > red[i - 1], `band ${i} is brighter than band ${i - 1}: ${colours}`);
});

test("the weakest light band is still visibly tinted, not white", () => {
  const first = bandColours("#0087DC", "light")[0];
  assert.notEqual(first.toLowerCase(), "#ffffff");
  assert.notEqual(first.toLowerCase(), "#fcfcfb");
});

test("an unknown theme is an error", () => {
  assert.throws(() => bandColours("#E4003B", "sepia"), /unknown theme/);
});

test("votes recorded without a usable total are 'no figures', and never listed as a party's share", () => {
  assert.deepEqual(partyShare({ status: "won", votes: null, total: 100 }, "Labour"), { kind: "no_figures" });
  assert.deepEqual(partyShare({ status: "won", votes: { Labour: 0 }, total: null }, "Labour"), { kind: "no_figures" });
  assert.deepEqual(partyOptions([{ votes: { Labour: 0 }, total: 0 }, { votes: { Labour: 3 }, total: null }, { votes: { Green: 1 } }]), []);
});

test("a small share sets a small maximum: 0.5% is not rounded away to 0", () => {
  assert.equal(shareScale([election({ A: 1, B: 199 })], "A").max, 0.5);
  assert.equal(shareScale([election({ A: 1, B: 199 }), election({ A: 3, B: 197 })], "A").max, 1.5);
});

test("party options with equal counts are ordered by name whatever order the areas came in", () => {
  assert.deepEqual(partyOptions([election({ Zed: 1, Green: 1 })]).map((o) => o.party), ["Green", "Zed"]);
  assert.deepEqual(partyOptions([election({ Green: 1, Zed: 1 })]).map((o) => o.party), ["Green", "Zed"]);
});
