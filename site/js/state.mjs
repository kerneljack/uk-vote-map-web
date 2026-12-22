// The page's choices (view, local areas, layer, party) and the rules that keep them valid.
const ALLOWED = Object.freeze({
  view: Object.freeze(["general", "local"]),
  localSet: Object.freeze(["wards", "divisions"]),
  layer: Object.freeze(["party", "share", "price"]),
});

export function initialState() {
  return { view: "general", localSet: "wards", layer: "party", party: null, maxPrice: null };
}

/** A new state with the given changes applied; anything invalid is an error, never silently ignored. */
export function update(state, changes) {
  const next = { ...state };
  for (const [key, value] of Object.entries(changes)) {
    if (key === "maxPrice") {                    // the house-price slider: null is no limit, otherwise pounds from 0 up
      if (value !== null && !(typeof value === "number" && Number.isFinite(value) && value >= 0)) throw new Error(`invalid maxPrice: ${value}`);
    } else if (key === "party") {                       // any party name the data has, or none
      if (value !== null && !(typeof value === "string" && value.length > 0)) throw new Error(`invalid party: ${value}`);
    } else {
      if (!Object.hasOwn(ALLOWED, key)) throw new Error(`unknown setting: ${key}`);
      if (!ALLOWED[key].includes(value)) throw new Error(`invalid ${key}: ${value}`);
    }
    next[key] = value;
  }
  return next;
}

export function datasetFor(state) {
  return state.view === "general" ? "constituencies" : state.localSet;
}

export function viewOf(state) {
  return state.view;
}
