# Changelog

## 0.0.1 (2026-12-20)

First public release: the data pipeline (`src/votemap/`), the static map page (`site/`), the Docker images, the deploy script and
the firewall. The map data is not included; see `DATA-SOURCES.md` for where each source file comes from.

- **Scope:** the map covers Great Britain. Northern Ireland's boundaries and results are left out of the data (the build reports how
  many it dropped).
- **Deploy:** `deploy.sh` scans the source before building and the web image before starting it, and stops if a scanner finds
  something or cannot run (`--allow-image-findings` deploys despite image findings while the source scan still blocks; `--no-scan` skips both scans). It reads `.env` without executing it and starts again from the
  updated file after the pull.
- **Firewall:** `scripts/install-firewall.sh` installs rules (`scripts/firewall.sh`, run as a root-owned copy) so that only the
  reverse proxy can reach the container.
- **Proxy example:** it fails closed until `<client-network>` is filled in and checks the container's certificate; `make-cert.sh`
  adds the name `uk-vote-map.internal` to every certificate for that.
- **Images:** the web base is `nginx/nginx-unprivileged:1.30.9-alpine-slim` and the tools base the Python image of 2026-11-28, both
  pinned by digest.
