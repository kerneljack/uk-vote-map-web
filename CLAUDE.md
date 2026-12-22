# CLAUDE.md

A static map of UK election results and house prices. A Python build (`src/votemap/`) joins downloaded open data and writes
GeoJSON into `site/data/`; the page (`site/`) is plain HTML and ES modules with a vendored MapLibre GL JS. No server code, no
database, no outside requests. `README.md` covers setup and deployment, `DATA-SOURCES.md` the source files, `ATTRIBUTION.md`
the licences.

## Commands

- `./scripts/test-all.sh`: every test (Python, JavaScript unit, headless browser). The browser tests need Node 22+ and a
  Chromium or Chrome (`CHROME_BIN=/path/to/chrome` if it is not found).
- Python only: `PYTHONPATH=src python3 -m pytest -q tests` (or `PYTHONPATH=src python3 -m unittest discover -s tests`: pytest is
  optional).
- JavaScript only: `node --test "site/js/*.test.mjs" tests/e2e/find-chrome.test.mjs`; browser only:
  `node --test tests/e2e/page.test.mjs tests/e2e/screenshots.test.mjs`. `node scripts/screenshots.mjs` retakes the README
  pictures from the built data (look at them before committing: the heading, the legend and the figures must match the README).
- `./scripts/build-images.sh` builds both Docker images (`--web`, `--tools`, `--scan`; the tools build runs the Python tests inside the image).
- `./scripts/build.sh` rebuilds the map data from `data/samples/`; `./scripts/serve.sh` serves `site/` on 127.0.0.1:8765.
- `./scripts/security-scan.sh`: vendored-file hashes, OSV advisories, Trivy (exit 2 means a scanner could not run, never a pass).

## Rules

- **Test first.** A failing test before the code that makes it pass; show the failure. After a change, mutation-test it: break
  the code on purpose (in a copy) and check that a test fails. A surviving mutant means the test is weak: fix the test.
- **No data in the repository.** `data/` (downloads) and `site/data/` (generated) are ignored: third-party licences, large files.
  Never commit sale addresses or any personal data.
- **Northern Ireland postcode data (BT postcodes) is never used**: it has a separate, restrictive licence. Northern Ireland is not
  mapped at all: the build drops its shapes and results (GSS codes starting with N, `_is_northern_ireland` in `build.py`)
  before anything is built, because ONS excludes "Northern Ireland data" from its free re-use permission.
- **Downloads are untrusted.** Read them with `python3 -I`, pass paths as arguments, keep scripts outside `data/`.
- **The build refuses to write a wrong map.** Its guards (unmatched results, coverage, dates, coordinates outside the UK) are
  collected and reported together; loosen one only with a reason and a test.
- **Supply chain:** Python packages are hash-pinned in `requirements.txt` (installed with `--require-hashes --only-binary=:all:`);
  MapLibre is vendored in `site/vendor/` with hashes pinned by `tests/test_vendor.py`; Docker bases are pinned by digest
  (`tests/test_docker.py`). No new dependency without asking; no `npm install`.
- **Strict content-security policy** (in the page and the Nginx configs): no inline script or style, no outside hosts.
- **Deploy trust:** `deploy.sh` scans the source before building and the web image before starting it; a scanner that finds
  something or could not run stops the deploy (`--allow-image-findings` lets only the image scan's findings through, the source scan still runs; `--no-scan` skips both scans and is the emergency exit; Trivy runs with `--exit-code 10` so its own errors are never read as findings). `.env` is read, never sourced or executed
  (`env_file_value`, the same code in `deploy.sh` and `scripts/install-firewall.sh`; a test compares them). The firewall service
  runs as root, so it runs a root-owned copy of `scripts/firewall.sh` installed by `scripts/install-firewall.sh`, never a file in
  the checkout. The firewall rule names the container's port (8443), not the published one, because `DOCKER-USER` sees packets
  after Docker's port mapping. Test the firewall by replaying packets against its dry-run output (`tests/test_firewall.py`).
- **Example configs are copied by readers:** the proxy example fails closed (an unfilled `<client-network>` stops `nginx -t`),
  checks the upstream certificate (`proxy_ssl_verify on`, `proxy_ssl_name uk-vote-map.internal`, the name `make-cert.sh` adds), and
  a test ties that name to the one the certificate script writes.
- **Licences:** the attribution lines in the page footer are required by the data licences; `tests/test_site.py` checks them
  against `ATTRIBUTION.md`. No party logos or candidate photos.
- **The image build runs the Python tests** (`RUN --network=none IN_IMAGE_BUILD=1`), without `.git`, data or `docs/`: a test must
  not depend on the network, on git, on who runs it, or on a file the Dockerfile does not copy.

## Public repository

- Placeholders only: `example.com`, the documentation addresses 192.0.2.x / 198.51.100.x / 203.0.113.x. Never real domains,
  addresses, hostnames, usernames or home paths.
- Describe deployments as a reference layout, not anyone's own setup.
- Every Markdown link and backticked repository path must exist. `tests/test_public_repo.py` checks that, and checks the tracked
  files against a private list of patterns named by `PUBLISH_DENYLIST` (kept outside the repository; skipped when unset).

## Working style

- Edit files with the Write/Edit tools, not shell heredocs.
- Do not install packages, run apt, or fetch anything with curl without asking first.
- Say plainly what was and was not verified (Docker, Nginx and Trivy often cannot run where the code is written).
- Do not push or deploy unless asked.
