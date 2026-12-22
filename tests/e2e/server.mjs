// A minimal static file server for the tests (Node only). /data/ can be served from a different folder
// than the rest of the site, so the tests can use small invented data instead of the 42 MB real files.
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import path from "node:path";

const TYPES = {
  ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
  ".js": "text/javascript; charset=utf-8", ".json": "application/json", ".geojson": "application/json",
  ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8",
};

export async function serve({ siteDir, dataDir = null, failPaths = [], failOncePaths = [], delayPaths = {} }) {
  const requests = [];
  const failedOnce = new Set();           // paths in failOncePaths that have already failed their one time
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, "http://localhost");
    const pathname = decodeURIComponent(url.pathname);
    requests.push(pathname);
    if (failOncePaths.includes(pathname) && !failedOnce.has(pathname)) {
      failedOnce.add(pathname);
      response.writeHead(500); response.end("deliberate one-off failure"); return;
    }
    if (failPaths.includes(pathname)) { response.writeHead(500); response.end("deliberate failure"); return; }
    if (delayPaths[pathname]) await new Promise((resolve) => setTimeout(resolve, delayPaths[pathname]));   // a slow connection
    const useData = dataDir && pathname.startsWith("/data/");
    const root = useData ? dataDir : siteDir;
    const relative = useData ? pathname.slice("/data/".length) : (pathname === "/" ? "index.html" : pathname.slice(1));
    const file = path.resolve(root, relative);
    if (file !== root && !file.startsWith(root + path.sep)) { response.writeHead(403); response.end("no"); return; }
    try {
      if (!(await stat(file)).isFile()) throw new Error("not a file");
      response.writeHead(200, { "content-type": TYPES[path.extname(file)] ?? "application/octet-stream", "cache-control": "no-store" });
      response.end(await readFile(file));
    } catch {
      response.writeHead(404);
      response.end("not found");
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    url: `http://127.0.0.1:${server.address().port}`,
    requests,
    close: () => new Promise((resolve) => { server.closeAllConnections(); server.close(resolve); }),
  };
}
