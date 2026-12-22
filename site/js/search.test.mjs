// Finding an area by typing part of its name (or its council). Run: node --test site/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildIndex, normalise, search } from "./search.mjs";

const area = (code, name, context = null) => ({ code, name, context });
const names = (results) => results.map((r) => `${r.name}|${r.context ?? ""}`);

test("normalising ignores case, accents, punctuation and treats & as and", () => {
  assert.equal(normalise("  Ynys   Môn "), "ynys mon");
  assert.equal(normalise("Béthesda"), "bethesda");
  assert.equal(normalise("Hatfield Peverel & Witham Rural ED"), "hatfield peverel and witham rural ed");
  assert.equal(normalise("St. Mary's-on-the-Hill"), "st mary s on the hill");
  assert.equal(normalise("Sinn Féin / Plaid Cymru"), "sinn fein plaid cymru");
  assert.equal(normalise(""), "");
  assert.equal(normalise(null), "");
  assert.equal(normalise(42), "");
});

test("accents and case do not stop a match in either direction", () => {
  const index = buildIndex([area("W1", "Ynys Môn"), area("W2", "Béthesda"), area("W3", "Cardiff Central")]);
  assert.deepEqual(names(search(index, "ynys mon")), ["Ynys Môn|"]);
  assert.deepEqual(names(search(index, "YNYS MÔN")), ["Ynys Môn|"]);
  assert.deepEqual(names(search(index, "bethesda")), ["Béthesda|"]);
  assert.deepEqual(names(search(index, "Béthesda")), ["Béthesda|"]);
});

test("exact names come first, then names starting with the query, then word starts, then anywhere", () => {
  const index = buildIndex([
    area("4", "Shabbey Road"), area("3", "Westbury Abbey"), area("2", "Abbey Wood"), area("1", "Abbey"),
  ]);
  assert.deepEqual(names(search(index, "abbey")), ["Abbey|", "Abbey Wood|", "Westbury Abbey|", "Shabbey Road|"]);
});

test("the council is searchable too, but a name match always outranks a council-only match", () => {
  const index = buildIndex([
    area("1", "Abbey", "Swale"), area("2", "Bridge", "Swale"), area("3", "Swale Marsh", "Dover"),
    area("4", "Abbey", "Leicester"),
  ]);
  assert.deepEqual(names(search(index, "swale")), ["Swale Marsh|Dover", "Abbey|Swale", "Bridge|Swale"]);
  assert.deepEqual(names(search(index, "abbey swale")), ["Abbey|Swale"]);          // every word must match something
  assert.deepEqual(names(search(index, "swale abbey")), ["Abbey|Swale"]);          // in any order
});

test("same-named areas stay distinct and ordered by council, whatever their codes or input order", () => {
  // codes deliberately disagree with the council order, so only the council can produce the right order
  const index = buildIndex([area("1", "Abbey", "Swale"), area("3", "Abbey", "Cotswold"), area("2", "Abbey", "Lincoln")]);
  assert.deepEqual(names(search(index, "abbey")), ["Abbey|Cotswold", "Abbey|Lincoln", "Abbey|Swale"]);
  assert.deepEqual(search(index, "abbey").map((r) => r.code), ["3", "2", "1"]);
});

test("areas identical in name and council are ordered by code so results never shuffle", () => {
  const index = buildIndex([area("9", "Abbey", "Swale"), area("1", "Abbey", "Swale"), area("5", "Abbey", "Swale")]);
  assert.deepEqual(search(index, "abbey").map((r) => r.code), ["1", "5", "9"]);
  assert.deepEqual(buildIndex([area("1", "Abbey", "Swale"), area("9", "Abbey", "Swale")]).length, 2);
});

test("names of equal length are ordered alphabetically, not by input order", () => {
  const index = buildIndex([area("1", "Abbey B"), area("2", "Abbey C"), area("3", "Abbey A")]);
  assert.deepEqual(names(search(index, "abbey")), ["Abbey A|", "Abbey B|", "Abbey C|"]);
});

test("a name containing the query anywhere outranks an area that only matches through its council", () => {
  const index = buildIndex([area("1", "Bridge", "Abbey Vale"), area("2", "Shabbey", "Zed")]);
  assert.deepEqual(names(search(index, "abbey")), ["Shabbey|Zed", "Bridge|Abbey Vale"]);
});

test("shorter names rank before longer ones in the same tier, even when the longer one sorts first alphabetically", () => {
  const index = buildIndex([area("1", "Castle Alpha Beta"), area("2", "Castle Zed"), area("3", "Castle")]);
  assert.deepEqual(names(search(index, "cas")), ["Castle|", "Castle Zed|", "Castle Alpha Beta|"]);
});

test("the limit is respected and defaults to 8", () => {
  const many = Array.from({ length: 30 }, (_, i) => area(String(i), `Abbey ${String(i).padStart(2, "0")}`));
  const index = buildIndex(many);
  assert.equal(search(index, "abbey").length, 8);
  assert.equal(search(index, "abbey", { limit: 3 }).length, 3);
  assert.equal(search(index, "abbey", { limit: 100 }).length, 30);
  assert.deepEqual(search(index, "abbey", { limit: 0 }), []);
});

test("short, empty, blank or non-string queries return nothing instead of everything", () => {
  const index = buildIndex([area("1", "Abbey"), area("2", "Bridge")]);
  for (const q of ["", " ", "a", " a ", "!!", "()", null, undefined, 42, {}]) {
    assert.deepEqual(search(index, q), [], JSON.stringify(q));
  }
  assert.equal(search(index, "ab").length, 1);   // two characters is enough
});

test("characters that mean something in a pattern language are just characters here", () => {
  const index = buildIndex([area("1", "Abbey"), area("2", "St (Mary) [East]")]);
  for (const q of ["(", "[", "\\", "*", ".*", "a|b", "^abbey$", "abbey)", "(?:abbey"]) {
    assert.doesNotThrow(() => search(index, q), q);
  }
  assert.deepEqual(names(search(index, ".*")), []);
  assert.deepEqual(names(search(index, "mary east")), ["St (Mary) [East]|"]);
});

test("ampersands and the word and are interchangeable", () => {
  const index = buildIndex([area("1", "Hatfield Peverel & Witham Rural"), area("2", "Salt and Pepper")]);
  assert.deepEqual(names(search(index, "peverel and witham")), ["Hatfield Peverel & Witham Rural|"]);
  assert.deepEqual(names(search(index, "peverel & witham")), ["Hatfield Peverel & Witham Rural|"]);
  assert.deepEqual(names(search(index, "salt & pepper")), ["Salt and Pepper|"]);
});

test("a blank context is no context at all", () => {
  const index = buildIndex([area("1", "Abbey", "   "), area("2", "Abbey Road", "")]);
  assert.deepEqual(search(index, "abbey").map((r) => r.context), [null, null]);
});

test("areas with no usable name or code are left out of the index, and the input is not modified", () => {
  const input = [area("1", "Abbey"), { code: "2", name: null, context: "Swale" }, { code: "", name: "Bridge" }, { code: "3" }, null];
  const before = JSON.stringify(input);
  const index = buildIndex(input);
  assert.deepEqual(names(search(index, "bridge")), []);
  assert.deepEqual(names(search(index, "abbey")), ["Abbey|"]);
  assert.deepEqual(names(search(index, "swale")), []);       // a nameless area must not surface through its council
  assert.equal(JSON.stringify(input), before);
});

test("results carry only what the page needs: code, name and context", () => {
  const index = buildIndex([{ ...area("1", "Abbey", "Swale"), election: { colour: "#fff" }, price: { median: 1 } }]);
  assert.deepEqual(search(index, "abbey"), [{ code: "1", name: "Abbey", context: "Swale" }]);
});
