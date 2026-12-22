// House-price classes, colours and legend labels.
// Eight ordered classes, one hue (violet) so the price layer can never be mistaken for a party colour.
// The ramps were generated in OKLCH and passed the dataviz validator (--ordinal), once per theme.

export const PRICE_RAMPS = Object.freeze({
  light: Object.freeze(["#b8a8ee", "#a48fe1", "#9076d4", "#7c5ec2", "#6849ab", "#553494", "#42227a", "#30145c"]),
  dark: Object.freeze(["#5b4590", "#6f57ab", "#8469c7", "#997fde", "#ae96f1", "#c2b1f8", "#d6cdf8", "#ece8fe"]),
});

// The lower edge of classes 1..7 in pounds. Class 0 is everything below the first edge.
const EDGES = Object.freeze([150_000, 200_000, 250_000, 300_000, 400_000, 500_000, 750_000]);

const LABELS = Object.freeze([
  "Under £150k", "£150k to £200k", "£200k to £250k", "£250k to £300k",
  "£300k to £400k", "£400k to £500k", "£500k to £750k", "£750k and over",
]);

function ramp(theme) {
  if (!Object.hasOwn(PRICE_RAMPS, theme)) throw new Error(`unknown theme: ${theme}`);
  return PRICE_RAMPS[theme];
}

/** 0..7, or null when the value is not a usable price. An exact edge belongs to the higher class. */
export function priceClass(price) {
  if (!Number.isFinite(price) || price < 0) return null;   // isFinite is false for strings, booleans, objects
  let cls = 0;
  while (cls < EDGES.length && price >= EDGES[cls]) cls += 1;
  return cls;
}

export function priceColour(price, theme) {
  const colours = ramp(theme);
  const cls = priceClass(price);
  return cls === null ? null : colours[cls];
}

export function legendEntries(theme) {
  const colours = ramp(theme);
  return LABELS.map((label, i) => ({ label, colour: colours[i] }));
}
