# Great Britain elections and house prices

A map of Great Britain (England, Scotland and Wales; Northern Ireland is not mapped). Colour it by who won the **2024 general election** (by constituency) or the **May 2026 local elections** (by
ward or county division), by **one party's share of the vote** (pick the party from a list), or by the **median house price**
(England and Wales; a slider, or a typed price like `200k`, blanks every area whose median is above it, leaving its outline).
Point at, click or search for an area to read its figures. A share is that party's votes as a percentage of all votes cast in the
area; the shading runs from 0% to the party's highest share, so a small party's differences are visible. In local wards that
elect several councillors each voter has several votes, so the share is of votes cast, not of voters.

![The 2024 general election by constituency, with one constituency's details pinned](docs/screenshots/general-election.png)

| One party's share of the vote | Median house price with a price limit |
|---|---|
| ![Reform UK's share of the vote by constituency in 2024](docs/screenshots/party-share.png) | ![Constituencies with a median price up to £400,000; dearer areas shown as empty outlines](docs/screenshots/price-limit.png) |

*The screenshots show data derived from these sources. Contains Parliamentary information licensed under the
[Open Parliament Licence v3.0](https://www.parliament.uk/site-information/copyright-parliament/open-parliament-licence/).
Contains HM Land Registry data © Crown copyright and database right 2021. This data is licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Contains OS data ©
Crown copyright and database right 2026. Contains Royal Mail data © Royal Mail copyright and database right 2026. Source:
Office for National Statistics licensed under the Open Government Licence v.3.0.*

It is a static site: no server code, no database, no login, no outside requests. A Python build joins open data (election
results, boundaries, Land Registry sales, the ONS postcode lookup) into GeoJSON files that the page loads.

**The repository holds no source or generated map data.** The source files are third-party licensed and large, and the map data
is generated from them: `DATA-SOURCES.md` says where each file comes from, `ATTRIBUTION.md` gives the licence of every dataset.
The screenshots above are the one thing that shows data derived from those sources, under the credits printed beneath them. The
code is MIT-licensed (`LICENSE`); the data keeps its own licences (see "Data licences" below). `CLAUDE.md` lists the rules a
change must follow.

## Everyday commands

| What | Command |
|---|---|
| Set up a new machine | `./scripts/setup.sh` (see below) |
| Run every test (Python, JavaScript, real browser) | `./scripts/test-all.sh` |
| Rebuild the map data from the downloaded sources | `./scripts/build.sh` (about 2 minutes; writes `site/data/`) |
| Try the site locally | `./scripts/serve.sh`, then open http://127.0.0.1:8765 |
| Retake the README screenshots | `node scripts/screenshots.mjs` (needs the built data in `site/data` and Chrome or Chromium; `--help` for options) |
| Security scan of the project | `./scripts/security-scan.sh` (see below) |
| Build the Docker images | `./scripts/build-images.sh` (both; `--web` or `--tools` for one, `--scan` to scan them afterwards, `--help` for more) |
| Security scan of the Docker images | `./scripts/scan-image.sh` (after building them) |
| Let only your reverse proxy reach the container | `sudo scripts/install-firewall.sh` (see "Firewall") |
| Run it in Docker | `docker compose up -d web` (see "Running it in Docker") |
| Update a running Docker deployment | `./deploy.sh` (git pull, scan the source, build the web image tagged with the commit, scan the image, start it only if both scans passed, wait for "healthy", print the rollback command). `--scan-only` builds and checks without starting; `--allow-image-findings` runs both scans and deploys even if the image scan reports findings (the source scan still runs and still blocks); `--no-scan` skips both scans (an emergency only). A scanner that could not run blocks the deploy like a finding does |

## Running it in Docker

The reference layout: a small server on a private network (for example a Raspberry Pi) runs the container, and a reverse proxy
on another machine forwards to it. The server needs only **Docker with the compose plugin** and git: no Python, Node or packages
on the host. There are two images from one `Dockerfile` (digest-pinned bases, non-root, read-only, no capabilities):

- **`web`**: Nginx serving the static site over **HTTPS** on port 8443 inside the container (published as `APP_PORT`, 8088). No
  Python, no data: the generated map data is *mounted* in read-only, so a monthly refresh never needs a rebuild or restart.
- **`tools`**: Python with the hash-pinned packages, for rebuilding the data. It runs **as you** and with **no network**. It
  builds only on **linux/arm64** (for example a Raspberry Pi): the package hashes are for aarch64 / Python 3.13 wheels, and pip
  refuses anything else (see `requirements.txt` for adding another platform). The `web` image has no such limit.

```
cp .env.example .env              # then set PI_LAN_IP (this machine's address on your private network: `hostname -I`),
                                  # TLS_CERT_DIR (below), and check HOST_UID / HOST_GID against `id -u` and `id -g`
mkdir -p data/site/data           # create it yourself: if Docker creates a missing folder it is owned by root
sudo install -d -m 755 -o "$USER" /etc/uk-vote-map/certs     # a folder for the certificate, owned by you
./scripts/make-cert.sh /etc/uk-vote-map/certs 192.0.2.10     # a self-signed app.crt and app.key for the site's HTTPS (your LAN IP)
sudo chown root:101 /etc/uk-vote-map/certs/app.key && sudo chmod 640 /etc/uk-vote-map/certs/app.key   # printed by the script
docker compose config             # prints the file with your values filled in: read it before the first start
```

To build both images in one go, run `./scripts/build-images.sh` (add `--scan` to scan them afterwards); the commands below do the
same step by step.

Put the map data in place, either by copying an existing build (`cp -r site/data/. data/site/data/`, or `scp` it from the
machine that built it), or by building it: download the sources into `data/samples/` (names are in `scripts/build.sh`), then
```
docker compose --profile tools build tools
docker compose --profile tools run --rm tools          # rebuilds the map data into data/site/data
```
Start the site:
```
docker compose build web
docker compose up -d web          # https://<PI_LAN_IP>:8088 (self-signed: curl -k) ; `docker compose ps` should say "healthy"
./scripts/scan-image.sh           # Trivy on both built images (needs the images built; sudo if your user cannot use Docker)
```
Point your reverse proxy at `https://<PI_LAN_IP>:8088` (`proxy_pass https://...`; `deploy/nginx-gateway-uk-vote-map.conf` is an
example). The port is published on that one address only, and the firewall below makes sure only your proxy machine can reach it.

### Firewall

Without it, any machine on the network can open `https://<PI_LAN_IP>:8088` directly and skip the proxy and whatever access rules
it enforces. Docker's own rules bypass `ufw`, so the rules go in the `DOCKER-USER` chain (`scripts/firewall.sh`): new connections
to the container are accepted **only from the proxy machine**. Set `GATEWAY_IP` in `.env` to the proxy machine's address, then:
```
sudo scripts/install-firewall.sh                 # or: sudo scripts/install-firewall.sh --gateway <proxy-lan-ip>
sudo /usr/local/sbin/uk-vote-map-firewall status # the rules, with packet counts (the counters rise when the proxy is used)
```
The installer copies the script to a root-owned file and runs that copy as a systemd service (`deploy/uk-vote-map-firewall.service`),
so the rules come back after a reboot or a Docker restart, and the service never runs a file from your checkout. The installer
itself is a script from your checkout that you run with `sudo`: read it first, and keep the checkout writable only by you. After a
`git pull` that changes `scripts/firewall.sh`, run the installer again; `./deploy.sh` says so when the installed copy is out of date.

- **Check it works:** from the proxy machine the site loads; from any other machine on the network `curl -k --max-time 5
  https://<PI_LAN_IP>:8088/` times out. Connections from the server itself bypass the chain, so testing with `curl` on the
  server proves nothing about the firewall.
- **The rule names the container's port (8443), not the published one (8088):** `DOCKER-USER` sees a packet after Docker has mapped
  the port, so a rule for 8088 would block the proxy. A test keeps that port equal to the one Nginx listens on.
- **IPv4 only**, and it needs the `iptables` command (Docker creates the `DOCKER-USER` chain it hooks into). To take it out:
  `sudo systemctl disable --now uk-vote-map-firewall` (this also removes the rules).
- It is one layer, not the whole answer: who may use the site is still decided at the proxy (see below).

The image build is its own check: `nginx -t` runs in the `web` build and the Python tests in the `tools` build (all but the ones
that read the repository's Docker files, deploy script or git checkout, which are not inside the image), so a broken config or
test stops the build. `deploy.sh` builds only `web`; build `tools` too after changing the Python code. If the web container
restarts in a loop, `docker compose logs web` names the cause (usually the key being unreadable by user 101, or `TLS_CERT_DIR`
pointing at the wrong folder).

**Monthly refresh:** download the new files, update their names in `scripts/build.sh`, then rebuild the tools image (it carries
its own copy of the script) and run it: `docker compose --profile tools build tools && docker compose --profile tools run --rm tools`.
The web container picks up the new data without a restart.

## Setting up on a new machine without Docker (a fresh clone)

A fresh clone has **no map data and no downloads**, so the site shows "Could not load the map data" until you add data. Do these
in order:

1. **`./scripts/setup.sh`**: checks your machine, creates `.venv`, installs only the hash-pinned Python packages, and runs
   the Python tests to prove it works. It never uses `sudo` unless you pass `--apt` (which shows the exact command and
   asks first). It is safe to run again.
2. **Get the map data**, either:
   - copy the `site/data/` folder from a machine that built it (about 42 MB; e.g. `scp -r other-machine:path/site/data site/`), or
   - download the source files into `data/samples/` (names and sources are in `DATA-SOURCES.md` and `scripts/build.sh`) and run
     `./scripts/build.sh`.
3. **`./scripts/serve.sh`** then open http://127.0.0.1:8765. It listens on this machine only.
4. Optional: `./scripts/test-all.sh` (every test) and `./scripts/security-scan.sh` (see below).

What you need depends on what you do. To **view** the site: only `python3` and the data. To **rebuild** the data: also the
packages from step 1. To **run the tests**: also Node 22+ (JavaScript and browser tests) and a Chromium or Chrome (set
`CHROME_BIN=/path/to/chrome` if it is not found). pytest is **not** needed: the tests run with Python's built-in `unittest`.
For **Trivy**: Docker.

The pinned Python packages are for **Linux aarch64 with Python 3.13**. On any other platform `setup.sh` will say so and pip
will refuse the install (by design): the hashes have to be added for that platform (the steps are at the top of
`requirements.txt`), never bypassed.

## Security scan

`./scripts/security-scan.sh` runs four checks and says plainly when one could not run (that is exit code 2, "incomplete",
never a pass):

1. the vendored MapLibre files still match the hashes that were verified;
2. every pinned Python package and the vendored MapLibre version are looked up in the public OSV advisory database (only
   package names and versions are sent);
3. **Trivy** (needs Docker, run from an image pinned by version and digest) scans for known vulnerabilities, committed
   secrets and misconfiguration. If your user cannot use Docker, run `sudo ./scripts/security-scan.sh`;
4. Gitleaks over the git history, if you have it installed (optional).

## Using it through a proxy

The page only uses relative addresses, no cookies and no login, so it works behind a reverse proxy at the root of a host or
under a path such as `/votemap/` (serve it with the trailing slash and have the proxy strip the prefix).

- **With Docker (above):** the proxy forwards to `https://<PI_LAN_IP>:8088`, HTTPS all the way, and **checks the certificate**:
  copy `app.crt` to the proxy machine and use `proxy_ssl_verify on` with `proxy_ssl_name uk-vote-map.internal`, as the example
  does (`scripts/make-cert.sh` puts that name in every certificate it makes; a certificate from an earlier version has to be made
  again). The container's Nginx only accepts private addresses (your LAN, Docker's bridge, the 100.64.0.0/10 range VPNs such as
  Tailscale use), so the proxy's address must be one of those.
- **Who may use it is decided at the proxy:** the page has no login, so the example allows one network (`allow`/`deny`) and shows
  `auth_basic` as the alternative. Close the other door too: the firewall (below) lets only the proxy machine reach the container.
- **Without Docker:** the proxy forwards to Nginx serving `site/` with `deploy/nginx-uk-vote-map.conf`, which is plain HTTP (it
  has no certificate): use it only where that hop stays on one machine or you accept an unencrypted LAN hop. That Nginx accepts
  the same private ranges only.
- **Simple, same machine only:** the proxy forwards to `./scripts/serve.sh` on 127.0.0.1. That server has no allow-list,
  compression or security headers, so do not bind it to a network address.
- Let the proxy pass `Content-Type` through unchanged. Do not let it inject scripts or styles: the page's content-security
  policy (set in the page and, with Nginx, in a header) blocks them, and the page would break.
- **Public exposure is a licensing question, not just a technical one.** Most of the data is under open licences that allow
  commercial and non-commercial use with attribution (see `ATTRIBUTION.md`). The exception is the Land Registry file's address
  fields, including the postcode the build uses to place each sale: they are Royal Mail and OS data, which may be used for
  personal and/or non-commercial use, or to display residential property price information. For any other use, such as a
  commercial site, ask Royal Mail first. The map itself shows only area medians and counts, never an address. Put a login at the
  proxy if the site is for you alone.

## Monthly refresh without Docker

1. Download the new Land Registry files (`pp-YYYY.csv`) and, quarterly, the new NSPL zip, into `data/samples/`.
2. Update the file names in `scripts/build.sh`, run it. The build **refuses to write a wrong map**: it stops and lists every
   reason (results with no shape, too many unmatched sales, an `as_of` date that does not match the data, and so on).
3. Run `./scripts/test-all.sh`, then copy `site/` to the server (see `deploy/nginx-uk-vote-map.conf` for the exact steps).

## Layout

- `src/votemap/`: the data pipeline (Python): postcode join, median prices, election shading, local-election parsing,
  reprojection (British National Grid to longitude/latitude), the build and its guards, the output writer, the command line.
- `site/`: the page. `index.html`, `style.css`, `js/` (small tested modules plus `app.mjs`), `vendor/` (MapLibre GL JS,
  vendored and hash-pinned: see its `SOURCE.md`), `data/` (generated, not committed).
- `tests/`: Python tests (`test_*.py`) and the browser tests (`tests/e2e/`, a dependency-free driver for headless Chromium).
- `deploy/`: the Nginx configs: one for a host Nginx and one inside the Docker image (both accept private networks only), and
  an example for the reverse proxy in front.
- `Dockerfile`, `docker-compose.yml`, `.env.example`, `.dockerignore`, `deploy.sh`: the Docker setup (see above).
- `data/samples/`: the downloaded source files (large, third-party licensed, not committed).
- `requirements.txt`: hash-pinned Python dependencies (pyproj, shapely, numpy, certifi).

## Data licences

The MIT licence in `LICENSE` covers the **code only** and grants no rights over any dataset. Every dataset keeps the licence its
publisher gave it: `ATTRIBUTION.md` lists each one with the wording it requires, and `DATA-SOURCES.md` says where to download it.
You download the files yourself, and by doing so you agree to each publisher's terms (the Land Registry says so on its download
page).

- Anyone who publishes a map built from this code keeps the credits in the page footer (a test checks them against
  `ATTRIBUTION.md`), and adds the ones that apply to anything else they publish, such as screenshots.
- Do not use Northern Ireland (BT) postcodes: that data has a separate, restrictive licence, and the build never uses it. The
  build also leaves Northern Ireland's boundaries and results out of the map.
- The Democracy Club data (CC BY 4.0) excludes party logos and candidate photos, and this project uses neither.
- The vendored MapLibre GL JS in `site/vendor/` is not covered by the MIT licence: it is BSD-3-Clause, and its licence text is in
  `site/vendor/maplibre-gl-6.15.0/LICENSE.txt`.
- This is a practical summary, not legal advice.

## Known limits

- **How the tests were checked:** the project's rule (see `CLAUDE.md`) is to break the code on purpose, in a copy, and confirm a
  test fails; that was done for the firewall rules, the deploy script, the proxy example and the Docker pins. Treat that as a
  habit of the project, not a proof that every line of the data pipeline has been checked that way.
- **Northern Ireland is not mapped.** The build leaves its 18 constituencies, its wards and districts, and the results for them
  out of the data (GSS codes starting with N; `site/data/build-report.json` says how many it dropped). It has no house prices here, its
  postcodes are never used, and ONS excludes "Northern Ireland data" from its free re-use permission.
- No house prices for Scotland: the Land Registry covers England and Wales only. Northern Ireland (BT) postcodes are never used
  (they have a separate, restrictive licence).
- 82 local-election ballots have no boundary (the new West and East Surrey wards, and one Essex division whose name ONS spells
  differently): they are listed in `site/data/build-report.json`, not guessed.
- The map has no street layer by choice. The price ramp's colours were checked for contrast; the party colours are the parties'
  usual colours.
