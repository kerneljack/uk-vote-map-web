#!/usr/bin/env bash
# Build the two Docker images from the project folder (run it from anywhere):
#
#   ./scripts/build-images.sh                 # both images: uk-vote-map-web:dev and uk-vote-map-tools:dev
#   ./scripts/build-images.sh --scan          # ... and scan them with Trivy afterwards (scripts/scan-image.sh)
#   ./scripts/build-images.sh --web           # only the web image (--tools: only the tools image)
#   ./scripts/build-images.sh --no-cache      # ignore Docker's build cache (a completely fresh build)
#   ./scripts/build-images.sh --tag abc123    # name the images :abc123 instead of :dev (or set IMAGE_TAG)
#
# web    the Nginx image that serves the site (the nginx config is checked while it builds).
# tools  the Python image that rebuilds the map data. Building it RUNS THE PYTHON TESTS inside the image (as root, with no network),
#        so a failing test stops the build, and it takes a few minutes. It builds only on linux/arm64 (the pinned package hashes in
#        requirements.txt are for aarch64 wheels), for example on a Raspberry Pi.
# The base images are pinned by digest in the Dockerfile, so nothing newer is pulled. This needs no .env (docker compose does).
# ./deploy.sh builds and scans the web image itself; use this script to build and check both by hand, for example before a release.
# Exit code: 0 built (and, with --scan, nothing found); 1 a build failed, or --scan found something; 2 it could not run (bad option,
# Docker unusable, tools image on another architecture, or --scan could not scan).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # an absolute path: nothing depends on the current folder

die() { echo "build-images: $*" >&2; exit 2; }

want_web=no want_tools=no scan=no tag="${IMAGE_TAG:-dev}"
cache=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --web)      want_web=yes; shift ;;
    --tools)    want_tools=yes; shift ;;
    --scan)     scan=yes; shift ;;
    --no-cache) cache=(--no-cache); shift ;;
    --tag)      [[ $# -ge 2 ]] || die "--tag needs a name"; tag="$2"; shift 2 ;;
    -h|--help)  sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d'; exit 0 ;;
    *)          die "unknown option '$1' (see --help)" ;;
  esac
done
if [[ "$want_web" == no && "$want_tools" == no ]]; then want_web=yes; want_tools=yes; fi
[[ "$tag" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || die "the tag '$tag' is not a usable image tag (letters, digits, _ . - ; at most 128; not starting with . or -)."

if [[ "$want_tools" == yes ]]; then
  case "$(uname -m)" in
    aarch64|arm64) ;;
    *) die "the tools image builds only on linux/arm64 (the hashes in requirements.txt are for aarch64 wheels), and this machine is $(uname -m). Build the web image alone with:  $0 --web" ;;
  esac
fi
command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 \
  || die "Docker is not installed, or this user cannot use it (is the daemon running? try:  sudo $0 ${*:-})."

images=()
build() { # $1 = the Dockerfile target, $2 = the image name
  echo "== Building $2 (target $1)"
  docker build --target "$1" -t "$2" ${cache[@]+"${cache[@]}"} "$ROOT"
  images+=("$2")
}
if [[ "$want_web" == yes ]]; then build web "uk-vote-map-web:${tag}"; fi
if [[ "$want_tools" == yes ]]; then build tools "uk-vote-map-tools:${tag}"; fi

echo
echo "Built: ${images[*]}"
if [[ "$scan" == yes ]]; then
  echo "== Scanning them (Trivy)"
  rc=0
  "$ROOT/scripts/scan-image.sh" "${images[@]}" || rc=$?
  exit "$rc"
fi
echo "Next:  docker compose up -d web          (or ./deploy.sh, which also scans the image and waits for it to be healthy)"
echo "       ./scripts/scan-image.sh ${images[*]}     (scan them with Trivy; or build again with --scan)"
if [[ "$want_tools" == yes ]]; then echo "       docker compose --profile tools run --rm tools     (rebuild the map data with the tools image)"; fi
