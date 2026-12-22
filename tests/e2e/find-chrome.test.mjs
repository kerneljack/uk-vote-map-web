// Where the browser tests look for Chromium: CHROME_BIN first, then the same names on PATH that scripts/setup.sh checks.
import assert from "node:assert/strict";
import { test } from "node:test";
import { findChrome } from "./browser.mjs";

const only = (...files) => (file) => files.includes(file);

test("CHROME_BIN wins when it is set", () => {
  assert.equal(findChrome({ CHROME_BIN: "/x/chrome", PATH: "/usr/bin" }, only("/usr/bin/chromium")), "/x/chrome");
});

test("otherwise the first of chromium, chromium-browser, google-chrome, google-chrome-stable found on PATH", () => {
  const env = { PATH: "/usr/local/bin:/usr/bin" };
  assert.equal(findChrome(env, only("/usr/bin/chromium")), "/usr/bin/chromium");
  assert.equal(findChrome(env, only("/usr/bin/google-chrome", "/usr/local/bin/chromium-browser")), "/usr/local/bin/chromium-browser");
  assert.equal(findChrome(env, only("/usr/bin/google-chrome-stable")), "/usr/bin/google-chrome-stable");
});

test("with nothing found it says how to fix it", () => {
  assert.throws(() => findChrome({ PATH: "/usr/bin" }, () => false), /no Chromium or Chrome found.*CHROME_BIN/);
  assert.throws(() => findChrome({}, () => false), /CHROME_BIN/);
});
