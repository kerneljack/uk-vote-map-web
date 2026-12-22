import { test } from "node:test";
import assert from "node:assert/strict";
import { datasetFor, initialState, update } from "./state.mjs";

test("the first state shows the winners, with no party chosen", () => {
  assert.deepEqual(initialState(), { view: "general", localSet: "wards", layer: "party", party: null, maxPrice: null });
});

test("'share' is a layer and a party is any non-empty name; null clears it", () => {
  const s = update(initialState(), { layer: "share", party: "Reform UK" });
  assert.deepEqual([s.layer, s.party], ["share", "Reform UK"]);
  assert.equal(update(s, { party: null }).party, null);
});

test("an empty or non-text party, an unknown layer and an unknown setting are errors, never ignored", () => {
  assert.throws(() => update(initialState(), { party: "" }), /invalid party/);
  assert.throws(() => update(initialState(), { party: 5 }), /invalid party/);
  assert.throws(() => update(initialState(), { party: {} }), /invalid party/);
  assert.throws(() => update(initialState(), { layer: "turnout" }), /invalid layer/);
  assert.throws(() => update(initialState(), { colour: "red" }), /unknown setting/);
});

test("update never changes the state it was given", () => {
  const before = initialState();
  update(before, { layer: "share", party: "Labour" });
  assert.deepEqual(before, initialState());
});

test("the dataset follows the view and the local sub-choice", () => {
  assert.equal(datasetFor(initialState()), "constituencies");
  assert.equal(datasetFor(update(initialState(), { view: "local" })), "wards");
  assert.equal(datasetFor(update(initialState(), { view: "local", localSet: "divisions" })), "divisions");
});

test("the price limit starts as none, and is any number from 0 up, or null for no limit", () => {
  assert.equal(initialState().maxPrice, null);
  assert.equal(update(initialState(), { maxPrice: 200_000 }).maxPrice, 200_000);
  assert.equal(update(initialState(), { maxPrice: 0 }).maxPrice, 0);
  assert.equal(update(update(initialState(), { maxPrice: 5 }), { maxPrice: null }).maxPrice, null);
});

test("a price limit that is negative, not a number, or not finite is an error", () => {
  for (const bad of [-1, NaN, Infinity, "200000", {}, undefined, true]) {
    assert.throws(() => update(initialState(), { maxPrice: bad }), /invalid maxPrice/, String(bad));
  }
});
