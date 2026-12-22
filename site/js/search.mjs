// Finding an area by typing part of its name or its council. No pattern language is involved:
// queries are cleaned to plain words and compared as text, so odd characters are harmless.

const MIN_QUERY_LENGTH = 2;
const DEFAULT_LIMIT = 8;

/** Lower case, no accents, "&" read as "and", everything else that is not a letter or digit becomes one space. */
export function normalise(value) {
  if (typeof value !== "string") return "";
  return value
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

const isText = (value) => typeof value === "string" && value.trim() !== "";

export function buildIndex(areas) {
  const index = [];
  for (const area of areas) {
    if (!area || !isText(area.name) || !isText(area.code)) continue;
    index.push({
      code: area.code, name: area.name, context: isText(area.context) ? area.context : null,
      n: normalise(area.name), c: normalise(area.context),
    });
  }
  return index;
}

// 0 name starts with it (an exact match is just the shortest of these), 1 a word of the name starts with it,
// 2 somewhere in the name, 3 only via the council.
function tier(entry, q) {
  if (entry.n.startsWith(q)) return 0;
  if (entry.n.includes(` ${q}`)) return 1;
  if (entry.n.includes(q)) return 2;
  return 3;
}

export function search(index, query, { limit = DEFAULT_LIMIT } = {}) {
  const q = normalise(query);
  if (q.length < MIN_QUERY_LENGTH) return [];
  const cap = Number.isInteger(limit) && limit >= 0 ? limit : DEFAULT_LIMIT;
  const tokens = q.split(" ");
  return index
    .filter((e) => tokens.every((t) => e.n.includes(t) || e.c.includes(t)))
    .map((e) => ({ e, tier: tier(e, q) }))
    .sort((a, b) =>
      a.tier - b.tier || a.e.n.length - b.e.n.length || cmp(a.e.n, b.e.n) || cmp(a.e.c, b.e.c) || cmp(a.e.code, b.e.code))
    .slice(0, cap)
    .map(({ e }) => ({ code: e.code, name: e.name, context: e.context }));
}

const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
