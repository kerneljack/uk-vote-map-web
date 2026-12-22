// Which colour an area is painted. Pure: the page only has to hand these colours to the map.
import { priceColour } from "./priceScale.mjs";

// Neutral "no data" colours: the validated palette's own gridline grey in each theme.
export const NO_DATA = Object.freeze({ light: "#e1e0d9", dark: "#383835" });

// What an area is filled with when the house-price slider rules it out: white (a quiet dark in the dark theme), so its outline stays
// visible but it plainly has no colour. Different from NO_DATA, which means "there is nothing to show here".
export const DISABLED = Object.freeze({ light: "#ffffff", dark: "#222221" });

export function fillColour(properties, { layer, theme }) {
  if (!properties) throw new Error("missing feature properties");
  if (!Object.hasOwn(NO_DATA, theme)) throw new Error(`unknown theme: ${theme}`);
  // Party colours are fixed per party (brand convention) and precomputed by the build, margin shading included.
  if (layer === "party") return properties.election?.colour ?? NO_DATA[theme];
  if (layer === "price") return priceColour(properties.price?.median, theme) ?? NO_DATA[theme];
  throw new Error(`unknown layer: ${layer}`);
}
