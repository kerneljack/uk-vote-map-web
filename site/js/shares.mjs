// A party's share of the vote in an area. Pure functions: election data in, numbers and colours out.
// The build stores each area's votes per party and the total of every vote cast; the share is worked out here.

export const BANDS = 5;

// The surface each theme draws on: a weak share fades towards it, the party's own colour is the strongest share.
const SURFACE = Object.freeze({ light: "#fcfcfb", dark: "#1a1a19" });
const WEAKEST = 0.2;     // the lowest band keeps a visible tint of the party colour

/** What an area says about one party:
 *  {kind: "share", pct, votes, total} | "not_stood" | "no_figures" (the build had no usable counts) | "no_election". */
export function partyShare(election, party) {
  if (!election) return { kind: "no_election" };
  const { votes, total } = election;
  if (!votes || !Number.isFinite(total) || total <= 0) return { kind: "no_figures" };
  if (!Object.hasOwn(votes, party)) return { kind: "not_stood" };
  return { kind: "share", pct: (100 * votes[party]) / total, votes: votes[party], total };
}

/** [{party, areas}]: every party with a share somewhere, by how many areas it has one in, then by name. */
export function partyOptions(elections) {
  const counts = new Map();
  for (const e of elections) {
    if (!e || !e.votes || !Number.isFinite(e.total) || e.total <= 0) continue;
    for (const party of Object.keys(e.votes)) counts.set(party, (counts.get(party) ?? 0) + 1);
  }
  return [...counts].map(([party, areas]) => ({ party, areas }))
    .sort((a, b) => b.areas - a.areas || (a.party < b.party ? -1 : a.party > b.party ? 1 : 0));
}

/** {max}: the party's highest share in any of these areas (0 when nobody voted for it). */
export function shareScale(elections, party) {
  let max = 0;
  for (const e of elections) {
    const r = partyShare(e, party);
    if (r.kind === "share" && r.pct > max) max = r.pct;
  }
  return { max };
}

/** The six edges of the five equal bands between 0 and max. */
export function bandEdges(max) {
  return Array.from({ length: BANDS + 1 }, (_, i) => (i * max) / BANDS);
}

/** 0..4. An exact edge belongs to the higher band; the maximum belongs to the top band. */
export function bandOf(pct, max) {
  if (!(max > 0)) return 0;
  return Math.min(BANDS - 1, Math.max(0, Math.floor((pct * BANDS) / max)));
}

function blend(hex, toward, strength) {
  const channel = (h, i) => parseInt(h.slice(i, i + 2), 16);
  const mixed = [1, 3, 5].map((i) => Math.round(channel(toward, i) * (1 - strength) + channel(hex, i) * strength));
  return "#" + mixed.map((c) => c.toString(16).padStart(2, "0")).join("").toUpperCase();
}

/** Five colours, weakest to strongest; the strongest is exactly `base`. */
export function bandColours(base, theme) {
  if (!Object.hasOwn(SURFACE, theme)) throw new Error(`unknown theme: ${theme}`);
  return Array.from({ length: BANDS }, (_, i) => blend(base, SURFACE[theme], WEAKEST + ((1 - WEAKEST) * i) / (BANDS - 1)));
}
