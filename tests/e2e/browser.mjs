// A tiny, dependency-free way to drive the real Chromium: Chrome DevTools Protocol over Node's built-in WebSocket.
// (No Playwright or Puppeteer: nothing to install, nothing extra to trust.)
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

/** CHROME_BIN, else the first of these names found on PATH (the same names scripts/setup.sh checks). */
const CHROME_NAMES = ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable"];
export function findChrome(env = process.env, exists = existsSync) {
  if (env.CHROME_BIN) return env.CHROME_BIN;
  const dirs = (env.PATH ?? "").split(path.delimiter).filter(Boolean);
  for (const name of CHROME_NAMES) {
    for (const dir of dirs) {
      const candidate = path.join(dir, name);
      if (exists(candidate)) return candidate;
    }
  }
  throw new Error(`no Chromium or Chrome found (looked for ${CHROME_NAMES.join(", ")} on PATH): set CHROME_BIN=/path/to/chrome`);
}

const KEYS = { ArrowLeft: 37, ArrowRight: 39, ArrowDown: 40, ArrowUp: 38, Enter: 13, Escape: 27, Tab: 9 };
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function launch({ width = 1280, height = 900 } = {}) {
  const profile = mkdtempSync(path.join(tmpdir(), "chrome-profile-"));
  const chrome = spawn(findChrome(), [
    "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--no-first-run", "--disable-extensions",
    "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
    `--window-size=${width},${height}`, `--user-data-dir=${profile}`, "--remote-debugging-port=0", "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });

  const endpoint = await new Promise((resolve, reject) => {
    let log = "";
    const timer = setTimeout(() => reject(new Error(`Chromium did not start:\n${log}`)), 30_000);
    chrome.stderr.on("data", (chunk) => {
      log += chunk;
      const match = /DevTools listening on (ws:\/\/\S+)/.exec(log);
      if (match) { clearTimeout(timer); resolve(match[1]); }
    });
    chrome.on("exit", (code) => reject(new Error(`Chromium exited early (${code}):\n${log}`)));
  });

  const socket = new WebSocket(endpoint);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  let nextId = 0;
  const pending = new Map();
  const listeners = [];
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id !== undefined) {
      const waiting = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) waiting.reject(new Error(`${waiting.method}: ${message.error.message}`));
      else waiting.resolve(message.result);
    } else {
      for (const listener of listeners) listener(message);
    }
  };
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const id = ++nextId;
    pending.set(id, { resolve, reject, method });
    socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });

  async function newPage() {
    const { targetId } = await send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    const call = (method, params) => send(method, params, sessionId);
    const problems = [];          // console errors, exceptions, failed requests, blocked-by-policy messages
    listeners.push((message) => {
      if (message.sessionId !== sessionId) return;
      const { method, params } = message;
      if (method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(params.type)) {
        problems.push(`console.${params.type}: ${params.args.map((a) => a.value ?? a.description).join(" ")}`);
      } else if (method === "Runtime.exceptionThrown") {
        problems.push(`exception: ${params.exceptionDetails.exception?.description ?? params.exceptionDetails.text}`);
      } else if (method === "Log.entryAdded" && ["error", "warning"].includes(params.entry.level)) {
        problems.push(`log.${params.entry.level}: ${params.entry.text} ${params.entry.url ?? ""}`.trim());
      } else if (method === "Network.loadingFailed" && !params.canceled) {
        problems.push(`request failed: ${params.errorText} ${params.blockedReason ?? ""}`.trim());
      }
    });
    await Promise.all(["Page", "Runtime", "Log", "Network"].map((domain) => call(`${domain}.enable`)));
    await call("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });

    const page = {
      problems,
      async goto(url) {
        const loaded = new Promise((resolve) => {
          const listener = (m) => { if (m.sessionId === sessionId && m.method === "Page.loadEventFired") resolve(); };
          listeners.push(listener);
        });
        await call("Page.navigate", { url });
        await loaded;
      },
      // Asks the browser under test to run an expression through the DevTools protocol (Runtime.evaluate).
      // This is NOT JavaScript eval() in this process: it is only ever given strings written in this repository's
      // own tests, never page content, network data or user input.
      async evaluate(expression) {
        const { result, exceptionDetails } = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
        if (exceptionDetails) throw new Error(`evaluate failed: ${exceptionDetails.exception?.description ?? exceptionDetails.text}`);
        return result.value;
      },
      async waitFor(expression, { timeout = 30_000, interval = 100, what = expression } = {}) {
        const deadline = Date.now() + timeout;
        let last;
        while (Date.now() < deadline) {
          try { last = await page.evaluate(expression); if (last) return last; } catch (error) { last = error.message; }
          await sleep(interval);
        }
        throw new Error(`timed out waiting for: ${what} (last value: ${JSON.stringify(last)})\nproblems so far: ${JSON.stringify(problems)}`);
      },
      async mouse(type, x, y, extra = {}) {
        await call("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1, ...extra });
      },
      async click(x, y) {
        await page.mouse("mouseMoved", x, y, { button: "none", clickCount: 0 });
        await page.mouse("mousePressed", x, y);
        await page.mouse("mouseReleased", x, y);
      },
      async type(text) { await call("Input.insertText", { text }); },
      async press(key) {
        const code = KEYS[key];
        const base = { key, code: key, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code };
        await call("Input.dispatchKeyEvent", { type: "rawKeyDown", ...base, ...(key === "Enter" ? { text: "\r" } : {}) });
        await call("Input.dispatchKeyEvent", { type: "keyUp", ...base });
      },
      async colourScheme(scheme) {
        await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
      },
      async resize(w, h) {
        await call("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: false });
      },
      async screenshot(file) {
        const { data } = await call("Page.captureScreenshot", { format: "png" });
        writeFileSync(file, Buffer.from(data, "base64"));
      },
      async close() { await send("Target.closeTarget", { targetId }); },
    };
    return page;
  }

  async function close() {
    try { socket.close(); } catch { /* already closed */ }
    chrome.kill("SIGKILL");
    await new Promise((resolve) => (chrome.exitCode !== null ? resolve() : chrome.once("exit", resolve)));
    rmSync(profile, { recursive: true, force: true });
  }
  return { newPage, close };
}
