// The house-price slider: which areas pass a "median at or below this price" limit. Pure functions.
// A limit of null means no limit: every area is shown exactly as before, priced or not. With any limit set, an area passes only
// if it has a real median at or below it, so areas with too few sales or no price data are hidden, never counted as cheap.
import { pounds } from "./describe.mjs";

export const STEP = 10_000;
export const MEDIAN_NONE = -1;     // the map filter's stand-in for "no median": below any limit's reach (a limit is never negative)

const isMedian = (m) => Number.isFinite(m) && m >= 0;      // Number.isFinite is false for text, null and undefined
const mediansOf = (features) => features.map((f) => f.properties.price?.median).filter(isMedian);
const areasWord = (n) => (n === 1 ? "area" : "areas");

/** {min, max, step} for the slider, or null when no area has a median. min and max are on the £10,000 steps. */
export function sliderBounds(features) {
  const medians = mediansOf(features);
  if (medians.length === 0) return null;
  const min = Math.floor(Math.min(...medians) / STEP) * STEP;
  let max = Math.ceil(Math.max(...medians) / STEP) * STEP;
  if (max === min) max = min + STEP;          // a slider with no travel is no slider
  return { min, max, step: STEP };
}

/** The slider's top position means no limit (null); anything lower is the limit itself. */
export function limitFromSlider(value, bounds) {
  return value >= bounds.max ? null : value;
}

/** Where the slider sits for a limit; a limit outside the range is held inside it. */
export function sliderFromLimit(limit, bounds) {
  if (limit === null) return bounds.max;
  return Math.min(bounds.max, Math.max(bounds.min, limit));
}

export function isShown(price, limit) {
  if (limit === null) return true;
  return isMedian(price?.median) && price.median <= limit;
}

/** The number the map's filter compares with the limit. */
export function medianForFilter(price) {
  return isMedian(price?.median) ? price.median : MEDIAN_NONE;
}

/** Text typed in the number box: "200000", "£200,000", "200k", "1.5m". "" is no limit (null); anything else is NaN. */
export function parsePrice(text) {
  if (typeof text !== "string") return NaN;
  if (text.trim() === "") return null;
  const match = /^(\d+(?:\.\d+)?)([km])?$/i.exec(text.replace(/[£,\s]/g, ""));
  if (!match) return NaN;
  const unit = { k: 1e3, m: 1e6 }[(match[2] ?? "").toLowerCase()] ?? 1;
  return Math.round(Number(match[1]) * unit);
}

export function limitSummary(features, limit) {
  const medians = mediansOf(features);
  const priced = `${medians.length} priced ${areasWord(medians.length)}`;
  if (limit === null) return `No limit: all ${priced}`;
  return `Up to ${pounds(limit)}: ${medians.filter((m) => m <= limit).length} of ${priced}`;
}

/** The map's fill colour with the limit applied: an area keeps its own colour only if its median is at or below the limit,
 *  and every other area (including those with no median) gets `disabled`. With no limit the fill is returned untouched. */
export function limitFillExpression(base, limit, disabled) {
  if (limit === null) return base;
  return ["case", ["all", [">=", ["get", "median"], 0], ["<=", ["get", "median"], limit]], base, disabled];
}

/** Why an area is greyed out by the limit ("its median £304,500 is above £280,000"), or null when it is not greyed out. */
export function outsideLimitReason(price, limit) {
  if (isShown(price, limit)) return null;
  return isMedian(price?.median) ? `its median ${pounds(price.median)} is above ${pounds(limit)}` : "it has no median price";
}
