// The words shown for an area. Pure functions: data in, plain strings out (the page inserts them with textContent).
// Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { describeArea, monthYear, pounds } from "./describe.mjs";

const generalWon = (over = {}) => ({
  code: "E14001279", name: "Hendon",
  election: { status: "won", winner: "Labour", colour: "#F8BFCE", margin_votes: 15, margin_pct: 0.0, ...over },
  price: { median: 495_000, count: 716 },
});

test("pounds and months are formatted the same way everywhere", () => {
  assert.equal(pounds(283_250), "£283,250");
  assert.equal(pounds(1_000_000), "£1,000,000");
  assert.equal(pounds(950), "£950");
  assert.equal(monthYear("2026-09-30"), "September 2026");
  assert.equal(monthYear("2028-02-29"), "February 2028");
  assert.equal(monthYear("2026-12-01"), "December 2026");
  assert.throws(() => monthYear("not a date"), /date/);
  assert.throws(() => monthYear("2026-13-01"), /date/);
  assert.throws(() => monthYear("2026-00-10"), /date/);
  assert.throws(() => monthYear("2026-09-00"), /date/);        // there is no day 0
  assert.throws(() => monthYear("2026-09-32"), /date/);        // and no day 32
  assert.equal(monthYear("2026-09-01"), "September 2026");     // the first and last real days are fine
  assert.equal(monthYear("2026-01-31"), "January 2026");
  assert.equal(pounds(1234.4), "£1,234");                      // rounded to the nearest pound, not cut off
  assert.equal(pounds(1234.5), "£1,235");
  assert.equal(pounds(1234.6), "£1,235");
});

test("a general-election seat says who won and by how many votes, and never shows a misleading 0.0%", () => {
  const d = describeArea(generalWon(), { view: "general", asOf: "2026-09-30" });
  assert.equal(d.title, "Hendon");
  assert.deepEqual(d.election.lines, ["Won by Labour", "Majority: 15 votes (under 0.1% of votes cast)"]);

  const big = describeArea(generalWon({ margin_votes: 12_345, margin_pct: 27.4 }), { view: "general", asOf: "2026-09-30" });
  assert.deepEqual(big.election.lines, ["Won by Labour", "Majority: 12,345 votes (27.4% of votes cast)"]);

  const one = describeArea(generalWon({ margin_votes: 1, margin_pct: 0.0 }), { view: "general", asOf: "2026-09-30" });
  assert.equal(one.election.lines[1], "Majority: 1 vote (under 0.1% of votes cast)");

  const exactlyTenth = describeArea(generalWon({ margin_votes: 90, margin_pct: 0.1 }), { view: "general", asOf: "2026-09-30" });
  assert.equal(exactlyTenth.election.lines[1], "Majority: 90 votes (0.1% of votes cast)");
});

test("the Speaker, independents, ties and missing results are described honestly", () => {
  const view = { view: "general", asOf: "2026-09-30" };
  assert.deepEqual(describeArea(generalWon({ winner: "Speaker" }), view).election.lines[0],
    "Won by the Speaker of the House of Commons (no party)");
  assert.equal(describeArea(generalWon({ winner: "Independent" }), view).election.lines[0], "Won by an independent");
  assert.deepEqual(describeArea(generalWon({ status: "tie", winner: null, margin_votes: 0 }), view).election.lines,
    ["Tied: no winner"]);
  assert.deepEqual(describeArea(generalWon({ status: "no_result", winner: null }), view).election.lines,
    ["No result available"]);
  assert.deepEqual(describeArea({ ...generalWon(), election: null }, view).election.lines,
    ["No election result for this area"]);
});

test("a local ward lists its seats largest first, a split ward says so, and no election says when", () => {
  const view = { view: "local", asOf: "2026-09-30" };
  const ward = (election) => ({ code: "E05000001", name: "Abbey", election, price: null });

  assert.deepEqual(describeArea(ward({ status: "won", winner: "Labour", colour: "#E4003B", seats: { Labour: 1 } }), view).election.lines,
    ["Won by Labour (1 seat)"]);
  assert.deepEqual(describeArea(ward({ status: "won", winner: "Labour", colour: "#E4003B",
    seats: { "Green Party": 1, Labour: 2 } }), view).election.lines,
    ["Won by Labour", "Seats: Labour 2, Green Party 1"]);
  assert.deepEqual(describeArea(ward({ status: "split", winner: null, colour: "#BDBDBD",
    seats: { "Reform UK": 1, "Green Party": 1 } }), view).election.lines,
    ["Split: no party has most seats", "Seats: Green Party 1, Reform UK 1"]);       // ties sorted by name
  assert.deepEqual(describeArea(ward(null), view).election.lines, ["No election here in May 2026"]);
});

test("prices say how many sales stand behind them, and why a price is missing", () => {
  const view = { view: "general", asOf: "2026-09-30" };
  const priced = describeArea(generalWon(), view).price;
  assert.equal(priced.heading, "House prices");
  assert.deepEqual(priced.lines, ["Median price: £495,000", "Based on 716 sales in the 12 months to September 2026"]);

  const oneSale = describeArea({ ...generalWon(), price: { median: 123_000, count: 1 } }, view).price;
  assert.equal(oneSale.lines[1], "Based on 1 sale in the 12 months to September 2026");

  const few = describeArea({ ...generalWon(), price: { median: null, count: 3 } }, view).price;
  assert.deepEqual(few.lines, ["Too few sales for a median (3 in the 12 months to September 2026; at least 10 are needed)"]);
  const none = describeArea({ ...generalWon(), price: { median: null, count: 0 } }, view).price;
  assert.deepEqual(none.lines, ["Too few sales for a median (0 in the 12 months to September 2026; at least 10 are needed)"]);

  const absent = describeArea({ ...generalWon(), price: null }, view).price;
  assert.deepEqual(absent.lines, ["No house price data for this area (the Land Registry covers England and Wales only)"]);
});

test("output is plain strings (no markup is ever built here) even when a name looks like markup", () => {
  const nasty = describeArea({ ...generalWon(), name: "<img src=x onerror=alert(1)>" }, { view: "general", asOf: "2026-09-30" });
  assert.equal(nasty.title, "<img src=x onerror=alert(1)>");           // passed through untouched: the page uses textContent
  assert.equal(typeof nasty.election.lines[0], "string");
});

test("unknown views and bad dates are errors, not guesses", () => {
  assert.throws(() => describeArea(generalWon(), { view: "sideways", asOf: "2026-09-30" }), /view/);
  assert.throws(() => describeArea(generalWon(), { view: "general", asOf: "soon" }), /date/);
});

// ---- vote share in the details ----
const votesOf = (v, extra = {}) => ({ status: "won", winner: "Labour", seats: { Labour: 1 }, margin_votes: 5, margin_pct: 1, votes: v,
  total: Object.values(v).reduce((a, b) => a + b, 0), ...extra });

test("with a party chosen, a general-election area states its share, votes and total", () => {
  const d = describeArea({ code: "X", name: "A", election: votesOf({ Labour: 18_000, Conservative: 32_000 }, { margin_votes: 5, margin_pct: 1 }), price: null },
    { view: "general", asOf: "2026-09-30", party: "Labour" });
  assert.deepEqual(d.share, { heading: "Vote share: Labour", lines: ["36.0% of votes (18,000 of 50,000)"] });
});

test("a local area says its share is of all votes cast, because voters may have several votes", () => {
  const d = describeArea({ code: "X", name: "A", election: votesOf({ Labour: 1_050, "Reform UK": 400 }), price: null },
    { view: "local", asOf: "2026-09-30", party: "Reform UK" });
  assert.deepEqual(d.share.lines, ["27.6% of all votes cast (400 of 1,450)"]);
});

test("the share is shown to one decimal place and a tiny one is not shown as 0", () => {
  const d = (v) => describeArea({ code: "X", name: "A", election: votesOf(v), price: null }, { view: "general", asOf: "2026-09-30", party: "G" }).share.lines[0];
  assert.equal(d({ G: 1, X: 2 }), "33.3% of votes (1 of 3)");
  assert.equal(d({ G: 1, X: 9_999 }), "under 0.1% of votes (1 of 10,000)");
  assert.equal(d({ G: 0, X: 5 }), "0.0% of votes (0 of 5)");
});

test("an area where the party did not stand, has no figures, or has no election says so in words", () => {
  const lines = (election) => describeArea({ code: "X", name: "A", election, price: null },
    { view: "general", asOf: "2026-09-30", party: "Green" }).share.lines;
  assert.deepEqual(lines(votesOf({ Labour: 5 })), ["Green did not stand here"]);
  assert.deepEqual(lines({ status: "won", winner: "Labour", margin_votes: 5, margin_pct: 1, votes: null, total: null }), ["No vote figures for this area"]);
  assert.deepEqual(lines(null), ["No election here"]);
});

test("without a party there is no share section", () => {
  const d = describeArea(generalWon(), { view: "general", asOf: "2026-09-30" });
  assert.equal(d.share, null);
});

test("a share between 0.1% and 1% is shown as it is, not as 'under 0.1%'", () => {
  const line = describeArea({ code: "X", name: "A", election: votesOf({ G: 1, X: 199 }), price: null },
    { view: "general", asOf: "2026-09-30", party: "G" }).share.lines[0];
  assert.equal(line, "0.5% of votes (1 of 200)");
});
