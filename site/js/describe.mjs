// The words shown for an area. Pure functions: data in, plain strings out.
// Nothing here builds markup: the page inserts these strings with textContent, so area names are never HTML.
import { partyShare } from "./shares.mjs";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
  "October", "November", "December"];

export function pounds(amount) {
  return "£" + String(Math.round(amount)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** "2026-09-30" -> "September 2026". Parsed by hand so a time zone can never shift the month. */
export function monthYear(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso));
  const month = match ? Number(match[2]) : 0;
  if (!match || month < 1 || month > 12 || Number(match[3]) < 1 || Number(match[3]) > 31) {
    throw new Error(`invalid date: ${iso}`);
  }
  return `${MONTHS[month - 1]} ${match[1]}`;
}

const plural = (n, one, many) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;

function winnerLabel(winner) {
  if (winner === "Speaker") return "the Speaker of the House of Commons (no party)";
  if (winner === "Independent") return "an independent";
  return winner;
}

function majority(votes, pct) {
  const share = pct < 0.1 ? "under 0.1%" : `${pct.toFixed(1)}%`;
  return `Majority: ${plural(votes, "vote", "votes")} (${share} of votes cast)`;
}

function seatList(seats) {
  const ordered = Object.entries(seats).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  return "Seats: " + ordered.map(([party, n]) => `${party} ${n}`).join(", ");
}

function generalLines(e) {
  if (!e) return ["No election result for this area"];
  if (e.status === "tie") return ["Tied: no winner"];
  if (e.status !== "won") return ["No result available"];
  return [`Won by ${winnerLabel(e.winner)}`, majority(e.margin_votes, e.margin_pct)];
}

function localLines(e) {
  if (!e) return ["No election here in May 2026"];
  const parties = Object.keys(e.seats ?? {});
  if (e.status === "split") return ["Split: no party has most seats", seatList(e.seats)];
  if (e.status !== "won") return ["No result available"];
  if (parties.length === 1) return [`Won by ${winnerLabel(e.winner)} (${plural(e.seats[parties[0]], "seat", "seats")})`];
  return [`Won by ${winnerLabel(e.winner)}`, seatList(e.seats)];
}

function priceLines(price, asOf) {
  const window = `in the 12 months to ${monthYear(asOf)}`;
  if (!price) return ["No house price data for this area (the Land Registry covers England and Wales only)"];
  if (price.median === null) {
    return [`Too few sales for a median (${price.count} ${window}; at least 10 are needed)`];
  }
  return [`Median price: ${pounds(price.median)}`, `Based on ${plural(price.count, "sale", "sales")} ${window}`];
}

function percent(pct) {
  return pct > 0 && pct < 0.1 ? "under 0.1%" : `${pct.toFixed(1)}%`;
}

function shareLines(election, party, view) {
  const r = partyShare(election, party);
  if (r.kind === "no_election") return ["No election here"];
  if (r.kind === "no_figures") return ["No vote figures for this area"];
  if (r.kind === "not_stood") return [`${party} did not stand here`];
  // Local wards can elect several councillors and a voter then has several votes: the share is of the votes, not the voters.
  const of = view === "local" ? "all votes cast" : "votes";
  return [`${percent(r.pct)} of ${of} (${r.votes.toLocaleString("en-GB")} of ${r.total.toLocaleString("en-GB")})`];
}

export function describeArea(properties, { view, asOf, party = null }) {
  if (view !== "general" && view !== "local") throw new Error(`unknown view: ${view}`);
  return {
    title: properties.name,
    code: properties.code,
    election: {
      heading: view === "general" ? "2024 general election" : "Local election, May 2026",
      lines: view === "general" ? generalLines(properties.election) : localLines(properties.election),
    },
    share: party === null ? null : { heading: `Vote share: ${party}`, lines: shareLines(properties.election, party, view) },
    price: { heading: "House prices", lines: priceLines(properties.price, asOf) },
  };
}
