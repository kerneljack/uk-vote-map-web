// The page: wires the tested pure modules to MapLibre and the DOM.
// Everything shown from the data goes in with textContent / createTextNode, never as markup.
import { Map as MapLibreMap, NavigationControl } from "../vendor/maplibre-gl-6.15.0/maplibre-gl.mjs";
import { describeArea, monthYear, pounds } from "./describe.mjs";
import { DISABLED, NO_DATA, fillColour } from "./fill.mjs";
import { bounds } from "./geometry.mjs";
import { limitFillExpression, limitFromSlider, limitSummary, medianForFilter, outsideLimitReason, parsePrice, sliderBounds, sliderFromLimit } from "./priceFilter.mjs";
import { partyLegend, priceLegendWithCounts, shareLegend, shareNote } from "./legend.mjs";
import { bandColours, bandOf, partyOptions, partyShare, shareScale } from "./shares.mjs";
import { buildIndex, search } from "./search.mjs";
import { datasetFor, initialState, update, viewOf } from "./state.mjs";

const UK_BOUNDS = [[-8.7, 49.8], [1.8, 60.9]];
const THEME_INK = { light: { background: "#fcfcfb", outline: "#898781", highlight: "#0b0b0b" },
                    dark: { background: "#1a1a19", outline: "#5c5b56", highlight: "#f0efec" } };

const elements = {
  map: document.getElementById("map"),
  legendList: document.getElementById("legend-list"),
  legendNote: document.getElementById("legend-note"),
  legendTitle: document.getElementById("legend-title"),
  detailsBody: document.getElementById("details-body"),
  detailsTitle: document.getElementById("details-title"),
  status: document.getElementById("status"),
  search: document.getElementById("search"),
  searchResults: document.getElementById("search-results"),
  localGroup: document.getElementById("local-set-group"),
  partyGroup: document.getElementById("party-group"),
  priceGroup: document.getElementById("price-filter-group"),
  priceLimit: document.getElementById("price-limit"),
  priceNumber: document.getElementById("price-limit-number"),
  priceSummary: document.getElementById("price-limit-summary"),
  party: document.getElementById("party"),
};

const dark = window.matchMedia("(prefers-color-scheme: dark)");
let theme = dark.matches ? "dark" : "light";
let state = initialState();
let meta = null;
let shown = null;                 // the dataset currently drawn: {name, collection, byCode, index}
let selectedCode = null;
let hoveredCode = null;
let activeResult = -1;
let requestCounter = 0;
let bandCodes = [];               // areas that currently carry a share band in the map's feature state
const loaded = new Map();         // dataset name -> {name, collection, byCode, index}

const emptyCollection = { type: "FeatureCollection", features: [] };

// ---------- small helpers ----------

function setStatus(message, isError = false) {
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
  elements.status.setAttribute("role", isError ? "alert" : "status");
}

async function loadJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url} could not be loaded (${response.status})`);
  return response.json();
}

function fillKey(layer, forTheme) {
  return `fill_${layer}_${forTheme}`;
}

/** Work out every colour once, so switching layer or theme is only a paint-property change. */
function prepare(name, collection) {
  const byCode = new globalThis.Map();
  const features = collection.features.map((feature) => {
    const properties = feature.properties;
    byCode.set(properties.code, { properties, geometry: feature.geometry });
    const fills = {};
    for (const layer of ["party", "price"]) {
      for (const t of ["light", "dark"]) fills[fillKey(layer, t)] = fillColour(properties, { layer, theme: t });
    }
    // median: what the price slider's map filter compares with (a sentinel below any limit when there is none)
    return { type: "Feature", geometry: feature.geometry, properties: { code: properties.code, median: medianForFilter(properties.price), ...fills } };
  });
  const index = buildIndex(collection.features.map((f) => f.properties));
  const parties = partyOptions(collection.features.map((f) => f.properties.election));
  return { name, collection: { type: "FeatureCollection", features }, byCode, index, parties,
           priceBounds: sliderBounds(collection.features),
           areas: collection.features };
}

async function loadDataset(name) {
  if (!loaded.has(name)) {
    const collection = await loadJson(`data/${name}.geojson`);
    loaded.set(name, prepare(name, collection));
  }
  return loaded.get(name);
}

// ---------- map ----------

const map = new MapLibreMap({
  container: elements.map,
  style: {
    version: 8,
    sources: { areas: { type: "geojson", data: emptyCollection, promoteId: "code" },
               context: { type: "geojson", data: emptyCollection } },       // the county outlines, drawn behind the county divisions
    layers: [
      { id: "background", type: "background", paint: { "background-color": THEME_INK[theme].background } },
      // Under everything else, and only in the county-divisions view: the divisions cover just the English counties with a county
      // council, so these outlines (white, like an area the price slider rules out) stop the rest of the UK being blank.
      { id: "context-fill", type: "fill", source: "context", layout: { visibility: "none" }, paint: { "fill-color": DISABLED[theme] } },
      { id: "context-outline", type: "line", source: "context", layout: { visibility: "none" },
        paint: { "line-color": THEME_INK[theme].outline,
                 "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.3, 8, 0.7, 11, 1.2] } },
      { id: "fill", type: "fill", source: "areas", paint: { "fill-color": ["get", fillKey("party", theme)] } },
      { id: "outline", type: "line", source: "areas",
        paint: { "line-color": THEME_INK[theme].outline,
                 "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.3, 8, 0.7, 11, 1.2] } },
      { id: "highlight", type: "line", source: "areas",
        paint: { "line-color": THEME_INK[theme].highlight,
                 "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 3.5,
                                ["boolean", ["feature-state", "hover"], false], 2, 0] } },
    ],
  },
  bounds: UK_BOUNDS,
  fitBoundsOptions: { padding: 20 },
  // Generous on purpose: a tight box makes MapLibre zoom IN until the box fills the screen, cropping the UK
  // on a short, wide window. This only stops the reader panning to the other side of the world.
  maxBounds: [[-30, 40], [20, 70]],
  minZoom: 3,
  attributionControl: false,
  dragRotate: false,
  pitchWithRotate: false,
});
map.addControl(new NavigationControl({ showCompass: false }), "top-right");
map.touchZoomRotate.disableRotation();

function partyColour(party) {
  return Object.hasOwn(meta.party_colours, party) ? meta.party_colours[party] : meta.other_colour;
}

/** What paints the areas. The winner and price colours are precomputed per area; a party's share depends on the
 *  party chosen, so each area carries a band number in the map's feature state and the expression turns it into a colour. */
function baseFill() {
  if (state.layer !== "share") return ["get", fillKey(state.layer, theme)];
  if (!state.party) return NO_DATA[theme];
  const colours = bandColours(partyColour(state.party), theme);
  const stops = colours.flatMap((colour, band) => [band, colour]);
  // coalesce first: to-number turns a missing value into 0, which would paint every such area in the weakest band
  return ["step", ["to-number", ["coalesce", ["feature-state", "band"], -1]], NO_DATA[theme], ...stops];
}

/** The fill with the house-price limit applied (only the price view has one): ruled-out areas are painted DISABLED. */
function fillExpression() {
  return limitFillExpression(baseFill(), activeLimit(), DISABLED[theme]);
}

/** Give every area where the chosen party has a share its band (and take the band off all the others). */
function paintShares() {
  for (const code of bandCodes) map.removeFeatureState({ source: "areas", id: code }, "band");
  bandCodes = [];
  if (state.layer !== "share" || !state.party || !shown) return;
  const { max } = shareScale(shown.areas.map((f) => f.properties.election), state.party);
  for (const { properties } of shown.areas) {
    const result = partyShare(properties.election, state.party);
    if (result.kind !== "share") continue;
    map.setFeatureState({ source: "areas", id: properties.code }, { band: bandOf(result.pct, max) });
    bandCodes.push(properties.code);
  }
}

function applyTheme() {
  map.setPaintProperty("background", "background-color", THEME_INK[theme].background);
  map.setPaintProperty("fill", "fill-color", fillExpression());
  map.setPaintProperty("outline", "line-color", THEME_INK[theme].outline);
  map.setPaintProperty("highlight", "line-color", THEME_INK[theme].highlight);
  map.setPaintProperty("context-fill", "fill-color", DISABLED[theme]);
  map.setPaintProperty("context-outline", "line-color", THEME_INK[theme].outline);
}

let contextRequested = false;

/** Fetch the county outlines the first time the county-divisions view needs them (never for the other views). */
async function ensureContext() {
  if (contextRequested) return;
  contextRequested = true;
  try {
    map.getSource("context").setData(await loadJson("data/counties.geojson"));
  } catch (error) {
    contextRequested = false;                    // so that choosing the divisions again tries again
    throw error;
  }
}

function showContext(visible) {
  for (const id of ["context-fill", "context-outline"]) map.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
}

function setFeatureState(code, key, value) {
  if (code !== null) map.setFeatureState({ source: "areas", id: code }, { [key]: value });
}

// ---------- the house-price slider ----------

/** The limit actually in force: only the house-price view is filtered. */
function activeLimit() {
  return state.layer === "price" ? state.maxPrice : null;
}

/** Grey out every area above the limit: only the fill is repainted (DISABLED). Nothing is filtered out of any layer, so a greyed-out
 *  area keeps its outline, can still be hovered (with the hover border) and selected, and its details say why it is greyed out. */
function applyPriceLimit() {
  map.setPaintProperty("fill", "fill-color", fillExpression());
}

function renderPriceControls() {
  const bounds = shown?.priceBounds ?? null;
  elements.priceGroup.hidden = state.layer !== "price" || bounds === null;
  if (bounds === null) return;
  elements.priceLimit.min = String(bounds.min);
  elements.priceLimit.max = String(bounds.max);
  elements.priceLimit.step = String(bounds.step);
  elements.priceLimit.value = String(sliderFromLimit(state.maxPrice, bounds));
  elements.priceNumber.value = state.maxPrice === null ? "" : String(state.maxPrice);
  elements.priceSummary.textContent = limitSummary(shown.areas, state.maxPrice);
}

function commitLimit(limit) {
  state = update(state, { maxPrice: limit });
  applyPriceLimit();
  renderPriceControls();
  renderLegend();
  refreshDetails();
}

elements.priceLimit.addEventListener("input", () => {
  if (shown?.priceBounds) commitLimit(limitFromSlider(Number(elements.priceLimit.value), shown.priceBounds));
});

elements.priceNumber.addEventListener("change", () => {
  const bounds = shown?.priceBounds;
  if (!bounds) return;
  const typed = elements.priceNumber.value;
  const price = parsePrice(typed);
  if (Number.isNaN(price)) {
    renderPriceControls();                       // put the box back to what is really in force
    setStatus(`Could not read "${typed.trim()}" as a price. Try 200000 or 200k.`);
    return;
  }
  commitLimit(price === null ? null : limitFromSlider(sliderFromLimit(price, bounds), bounds));
});

// ---------- details panel ----------

function appendSection(container, heading, lines) {
  const section = document.createElement("section");
  const h = document.createElement("h4");
  h.textContent = heading;
  section.append(h);
  const list = document.createElement("ul");
  for (const line of lines) {
    const item = document.createElement("li");
    item.textContent = line;
    list.append(item);
  }
  section.append(list);
  container.append(section);
}

function showDetails(code) {
  elements.detailsBody.replaceChildren();
  const area = code === null ? null : shown?.byCode.get(code);
  if (!area) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = "Move over an area, or search for one by name.";
    elements.detailsBody.append(note);
    return;
  }
  const d = describeArea(area.properties, { view: viewOf(state), asOf: meta.as_of,
                                            party: state.layer === "share" ? state.party : null });
  const title = document.createElement("h3");
  title.textContent = d.title;
  elements.detailsBody.append(title);
  if (area.properties.context) {
    const context = document.createElement("p");
    context.className = "context";
    context.textContent = area.properties.context;
    elements.detailsBody.append(context);
  }
  appendSection(elements.detailsBody, d.election.heading, d.election.lines);
  if (d.share) appendSection(elements.detailsBody, d.share.heading, d.share.lines);
  const reason = outsideLimitReason(area.properties.price, activeLimit());
  appendSection(elements.detailsBody, d.price.heading,
    reason === null ? d.price.lines : [...d.price.lines, `Outside the price limit: ${reason}`]);
}

function refreshDetails() {
  showDetails(selectedCode ?? hoveredCode);
}

// ---------- legend ----------

function renderLegend() {
  elements.legendList.replaceChildren();
  if (!shown) return;
  const features = shown.areas;
  const entries = state.layer === "party" ? partyLegend(features, meta)
    : state.layer === "share" ? (state.party ? shareLegend(features, state.party, meta, theme) : [])
    : priceLegendWithCounts(features, theme, activeLimit());
  for (const entry of entries) {
    if (state.layer !== "party" && entry.count === 0 && entry.colour === null) continue;    // an empty grey row is not listed
    const item = document.createElement("li");
    const swatch = document.createElement("span");
    swatch.className = entry.colour === null ? "swatch no-data" : "swatch";
    swatch.style.backgroundColor = entry.colour ?? NO_DATA[theme];     // CSSOM assignment: allowed by the CSP
    swatch.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = `${entry.label} (${entry.count.toLocaleString("en-GB")})`;
    item.append(swatch, label);
    elements.legendList.append(item);
  }
  const month = monthYear(meta.as_of);
  elements.legendTitle.textContent = state.layer === "party" ? "Winning party"
    : state.layer === "share" ? (state.party ? `Vote share: ${state.party}` : "Vote share") : "Median house price";
  const note = state.layer === "price"
    ? (activeLimit() === null
      ? `Standard sales in the 12 months to ${month}. Grey: too few sales or no data.`
      : `Standard sales in the 12 months to ${month}. Areas above ${pounds(activeLimit())}, and areas with no median, are shown as empty outlines; point at one to see its name.`)
    : state.layer === "share"
      ? (state.party ? shareNote(shareScale(features.map((f) => f.properties.election), state.party).max, state.view)
                     : "This map data has no vote figures: rebuild it with ./scripts/build.sh.")
    : state.view === "general"
      ? "Paler colours mean a narrower majority. Grey: no clear winner."
      : "Each area takes the colour of the party with most seats. Pale grey: no election here in May 2026.";
  elements.legendNote.textContent = shown.name === "divisions" ? `${note} White areas have no county divisions.` : note;
}

// ---------- choosing a dataset and layer ----------

/** Move to a new set of choices. The choices are only committed once their data has loaded, so the controls,
 *  the legend and the map can never disagree; on failure the controls go back to what is actually shown. */
async function applyState(next = state) {
  const request = ++requestCounter;
  const name = datasetFor(next);
  try {
    if (!loaded.has(name)) setStatus(`Loading ${name}...`);
    const dataset = await loadDataset(name);
    if (request !== requestCounter) return;           // the reader has chosen something else since
    state = next;
    if (state.layer === "share") {                   // keep the chosen party if it stood in these areas, else the most contested
      const stood = dataset.parties.some((p) => p.party === state.party);
      state = update(state, { party: stood ? state.party : (dataset.parties[0]?.party ?? null) });
    }
    elements.localGroup.hidden = state.view !== "local";
    elements.partyGroup.hidden = state.layer !== "share";
    fillPartyList(dataset);
    if (shown?.name !== name) {
      selectedCode = null;
      hoveredCode = null;
      map.getSource("areas").setData(dataset.collection);
      shown = dataset;
      state = update(state, { maxPrice: null });      // prices differ a lot between kinds of area: start again at no limit
    }
    map.setPaintProperty("fill", "fill-color", fillExpression());
    paintShares();
    applyPriceLimit();
    renderPriceControls();
    renderLegend();
    refreshDetails();
    closeResults();
    elements.search.value = "";
    setStatus(`Data as of ${monthYear(meta.as_of)}.`);
    showContext(name === "divisions");
    if (name === "divisions") {
      try {
        await ensureContext();
      } catch (error) {                          // not fatal: the divisions are fine without their backdrop
        if (request === requestCounter) setStatus(`Could not load the county outlines (${error.message}); the divisions are shown without them.`);
      }
    }
  } catch (error) {
    if (request === requestCounter) {
      writeControls(state);
      elements.localGroup.hidden = state.view !== "local";
      elements.partyGroup.hidden = state.layer !== "share";
      setStatus(`Could not load the map data: ${error.message}`, true);
    }
  }
}

function fillPartyList(dataset) {
  elements.party.replaceChildren();
  for (const { party, areas } of dataset.parties) {
    const option = document.createElement("option");
    option.value = party;
    option.textContent = `${party} (${areas.toLocaleString("en-GB")} ${areas === 1 ? "area" : "areas"})`;
    elements.party.append(option);
  }
  if (state.party) elements.party.value = state.party;
}

elements.party.addEventListener("change", () => applyState(update(state, { party: elements.party.value })));

function readControls() {
  const changes = {};
  for (const name of ["view", "localSet", "layer"]) {
    const checked = document.querySelector(`input[name="${name}"]:checked`);
    if (checked) changes[name] = checked.value;
  }
  return changes;
}

function writeControls(current) {
  for (const name of ["view", "localSet", "layer"]) {
    const input = document.querySelector(`input[name="${name}"][value="${current[name]}"]`);
    if (input) input.checked = true;
  }
}

for (const input of document.querySelectorAll('input[name="view"], input[name="localSet"], input[name="layer"]')) {
  input.addEventListener("change", () => applyState(update(state, readControls())));
}

// ---------- hovering, clicking, selecting ----------

function featureAt(point) {
  const hit = map.queryRenderedFeatures(point, { layers: ["fill"] })[0];
  return hit ? hit.properties.code : null;
}

map.on("mousemove", (event) => {
  const code = featureAt(event.point);
  map.getCanvas().style.cursor = code ? "pointer" : "";
  if (code === hoveredCode) return;
  setFeatureState(hoveredCode, "hover", false);
  hoveredCode = code;
  setFeatureState(hoveredCode, "hover", true);
  refreshDetails();
});

map.on("mouseout", () => {
  setFeatureState(hoveredCode, "hover", false);
  hoveredCode = null;
  refreshDetails();
});

function select(code) {
  setFeatureState(selectedCode, "selected", false);
  selectedCode = code;
  setFeatureState(selectedCode, "selected", true);
  refreshDetails();
}

map.on("click", (event) => select(featureAt(event.point)));

// ---------- searching ----------

function closeResults() {
  elements.searchResults.hidden = true;
  elements.searchResults.replaceChildren();
  elements.search.setAttribute("aria-expanded", "false");
  elements.search.removeAttribute("aria-activedescendant");
  activeResult = -1;
}

function choose(code) {
  const area = shown?.byCode.get(code);
  if (!area) return;
  select(code);
  map.fitBounds(bounds(area.geometry), { padding: 60, maxZoom: 11 });
  closeResults();
  const reason = outsideLimitReason(area.properties.price, activeLimit());
  if (reason !== null) setStatus(`${area.properties.name} is outside the price limit (${reason}).`);   // it is greyed out: say why
}

function setActive(position) {
  const options = [...elements.searchResults.children];
  activeResult = position;
  options.forEach((option, i) => option.setAttribute("aria-selected", String(i === position)));
  if (position >= 0) elements.search.setAttribute("aria-activedescendant", options[position].id);
  else elements.search.removeAttribute("aria-activedescendant");
}

elements.search.addEventListener("input", () => {
  closeResults();
  if (!shown) return;
  const results = search(shown.index, elements.search.value);
  results.forEach((result, i) => {
    const option = document.createElement("li");
    option.id = `search-option-${i}`;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", "false");
    const name = document.createElement("span");
    name.textContent = result.name;
    option.append(name);
    if (result.context) {
      const context = document.createElement("span");
      context.className = "context";
      context.textContent = `, ${result.context}`;
      option.append(context);
    }
    option.addEventListener("mousedown", (event) => { event.preventDefault(); choose(result.code); });
    elements.searchResults.append(option);
  });
  if (results.length === 0 && elements.search.value.trim().length >= 2) {
    const none = document.createElement("li");
    none.className = "none";
    none.textContent = "No area matches";
    elements.searchResults.append(none);
  }
  elements.searchResults.hidden = elements.searchResults.children.length === 0;
  elements.search.setAttribute("aria-expanded", String(!elements.searchResults.hidden));
  elements.searchResults.dataset.codes = results.map((r) => r.code).join(" ");
});

elements.search.addEventListener("keydown", (event) => {
  const options = [...elements.searchResults.querySelectorAll('[role="option"]')];
  if (event.key === "ArrowDown" && options.length) {
    event.preventDefault();
    setActive((activeResult + 1) % options.length);
  } else if (event.key === "ArrowUp" && options.length) {
    event.preventDefault();
    setActive((activeResult - 1 + options.length) % options.length);
  } else if (event.key === "Enter" && activeResult >= 0) {
    event.preventDefault();
    choose(elements.searchResults.dataset.codes.split(" ")[activeResult]);
  } else if (event.key === "Escape") {
    event.preventDefault();       // a search box would clear itself: the first Escape only closes the list
    closeResults();
  }
});

elements.search.addEventListener("blur", closeResults);

// ---------- theme ----------

dark.addEventListener("change", (event) => {
  theme = event.matches ? "dark" : "light";
  applyTheme();
  renderLegend();
});

// ---------- start ----------

async function start() {
  try {
    meta = await loadJson("data/meta.json");
  } catch (error) {
    setStatus(`Could not load the map data: ${error.message}`, true);
    return;
  }
  await new Promise((resolve) => (map.loaded() ? resolve() : map.once("load", resolve)));
  // The construction-time fit used the container's size before the page had finished laying out: refit now.
  map.resize();
  map.fitBounds(UK_BOUNDS, { padding: 20, animate: false });
  await applyState();
}

window.__vote = { map, state: () => ({ ...state, theme, selectedCode, hoveredCode, dataset: shown?.name ?? null }), ready: start() };
