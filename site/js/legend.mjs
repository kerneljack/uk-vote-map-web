// The legends, built from the areas actually on screen so they only list what the reader can see.
import { isShown } from "./priceFilter.mjs";
import { legendEntries, priceClass } from "./priceScale.mjs";
import { BANDS, bandColours, bandEdges, bandOf, partyShare, shareScale } from "./shares.mjs";

const NO_ELECTION = "No election here";
const NO_WINNER = "No clear winner";
const NO_DATA_LABELS = new Set([NO_ELECTION, NO_WINNER]);

/** [{label, colour, count}] by winner, biggest group first; colour is null where the page paints its neutral. */
export function partyLegend(features, meta) {
  const groups = new Map();
  const add = (label, colour) => {
    const g = groups.get(label) ?? { label, colour, count: 0 };
    g.count += 1;
    groups.set(label, g);
  };
  for (const { properties } of features) {
    const e = properties.election;
    if (!e) add(NO_ELECTION, null);
    else if (e.status !== "won") add(NO_WINNER, meta.no_result_colour);
    else add(e.winner, meta.party_colours[e.winner] ?? meta.other_colour);   // the base colour, not the margin tint
  }
  return [...groups.values()].sort((a, b) =>
    b.count - a.count || NO_DATA_LABELS.has(a.label) - NO_DATA_LABELS.has(b.label) || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0));
}

/** The eight price classes with how many areas fall in each, then the two ways an area can have no price.
 *  With a price limit only the areas still shown are counted, and the rows with nothing in them are dropped. */
export function priceLegendWithCounts(features, theme, limit = null) {
  const entries = legendEntries(theme).map((e) => ({ ...e, count: 0 }));
  let tooFew = 0;
  let none = 0;
  for (const { properties } of features) {
    const price = properties.price;
    if (limit !== null && !isShown(price, limit)) continue;
    if (!price) none += 1;
    else if (price.median === null) tooFew += 1;
    else entries[priceClass(price.median)].count += 1;
  }
  const all = [...entries,
    { label: "Too few sales for a median", colour: null, count: tooFew },
    { label: "No price data", colour: null, count: none }];
  return limit === null ? all : all.filter((e) => e.count > 0);
}

/** A share written with 0 decimals for a big maximum and 1 for a small one, so the bands stay distinguishable. */
function shareFigure(n, max) {
  return n.toFixed(max >= 20 ? 0 : 1);
}

/** The sentence under the share legend. */
export function shareNote(max, view) {
  const base = `Shaded from 0% to ${shareFigure(max, max)}%, this party's highest share here. A stronger colour means a bigger share. Grey: no share to show.`;
  return view === "local"
    ? `${base} Shares are of all votes cast: a ward that elects several councillors gives each voter several votes.`
    : base;
}

/** The party's share legend: five bands from 0 to its highest share (with how many areas fall in each), then the three
 *  ways an area can have no share. Colour null = the page paints its neutral grey. */
export function shareLegend(features, party, meta, theme) {
  const elections = features.map((f) => f.properties.election);
  const base = Object.hasOwn(meta.party_colours, party) ? meta.party_colours[party] : meta.other_colour;
  const { max } = shareScale(elections, party);
  const colours = bandColours(base, theme);
  const edges = bandEdges(max);
  const text = (n) => shareFigure(n, max);
  const bands = Array.from({ length: BANDS }, (_, i) =>
    ({ label: `${text(edges[i])}% to ${text(edges[i + 1])}%`, colour: colours[i], count: 0 }));
  const none = { not_stood: 0, no_figures: 0, no_election: 0 };
  for (const election of elections) {
    const r = partyShare(election, party);
    if (r.kind === "share") bands[bandOf(r.pct, max)].count += 1;
    else none[r.kind] += 1;
  }
  return [...bands,
    { label: "Did not stand", colour: null, count: none.not_stood },
    { label: "No vote figures", colour: null, count: none.no_figures },
    { label: "No election here", colour: null, count: none.no_election }];
}
