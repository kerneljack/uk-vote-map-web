#!/usr/bin/env bash
# Serve the site with Python's built-in web server. Run: ./scripts/serve.sh [port] [address]
#
#   ./scripts/serve.sh                  http://127.0.0.1:8765, reachable only from this machine
#   ./scripts/serve.sh 8765 127.0.0.1   the same, spelled out (use this behind a reverse proxy on the same machine)
#
# This is for trying the site and for sitting behind a proxy on the SAME machine. It has no allow-list, no compression
# and no security headers, so do not bind it to a network address: for that use Nginx with deploy/nginx-uk-vote-map.conf.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${1:-8765}"
BIND="${2:-127.0.0.1}"

if [ ! -f "$ROOT/site/data/meta.json" ]; then
  echo "site/data does not exist, so the page would only show 'Could not load the map data'." >&2
  echo "Copy site/data from the machine that built it, or run ./scripts/build.sh (see README.md)." >&2
  exit 2
fi

case "$BIND" in
  127.0.0.1|localhost|::1) ;;
  *) echo "WARNING: binding to $BIND makes the site readable by anyone who can reach that address, with no allow-list." >&2
     echo "         Use Nginx (deploy/nginx-uk-vote-map.conf) for anything beyond loopback." >&2 ;;
esac

echo "Serving $ROOT/site on http://$BIND:$PORT  (Ctrl-C to stop)"
exec python3 -m http.server "$PORT" --bind "$BIND" --directory "$ROOT/site"
