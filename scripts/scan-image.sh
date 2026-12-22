#!/usr/bin/env bash
# Scan the BUILT Docker images with Trivy (the project's files are scanned by ./scripts/security-scan.sh).
#
#   ./scripts/scan-image.sh                       scans uk-vote-map-web:${IMAGE_TAG:-dev} and uk-vote-map-tools:${IMAGE_TAG:-dev}
#   ./scripts/scan-image.sh some-image:tag ...    scans the images you name
#
# The image is saved to a tarball and Trivy scans the TARBALL, so Trivy is never given the
# Docker socket (which would let it control Docker). Trivy runs from an image pinned by version AND digest, never :latest (that
# tag was replaced with a credential-stealing image in March 2026, GHSA-69fq-xp46-6x23). Only vulnerabilities that have a fix are
# reported at HIGH and CRITICAL; set SEVERITY=MEDIUM,HIGH,CRITICAL to see more. Trivy downloads its own database on first run.
#
# Exit code: 0 = nothing found in any image, 1 = findings, 2 = INCOMPLETE (Docker not usable, or an image was not built).
# If your user cannot use Docker, run it with sudo.
set -uo pipefail

TRIVY_IMAGE="aquasec/trivy:0.76.0@sha256:2416d1f74045b57274df1a340eee6b510cacd73c66a6ccb8da092b117eb7d222"
SEVERITY="${SEVERITY:-HIGH,CRITICAL}"
TAG="${IMAGE_TAG:-dev}"

if [ "$#" -gt 0 ]; then
  images=("$@")
else
  images=("uk-vote-map-web:$TAG" "uk-vote-map-tools:$TAG")
fi

if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "INCOMPLETE: Docker is not installed or this user cannot use it (try: sudo $0). Nothing was scanned." >&2
  exit 2
fi

workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT

findings=0
incomplete=0
for image in "${images[@]}"; do
  printf '\n=== %s ===\n' "$image"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "INCOMPLETE: this image has not been built (docker compose build web; docker compose --profile tools build tools)." >&2
    incomplete=1
    continue
  fi
  if ! docker save "$image" -o "$workdir/image.tar"; then
    echo "INCOMPLETE: could not save the image to scan it." >&2
    incomplete=1
    continue
  fi
  docker run --rm \
    -v "$workdir":/work:ro \
    -v trivy-cache:/root/.cache \
    "$TRIVY_IMAGE" image --input /work/image.tar \
      --severity "$SEVERITY" --ignore-unfixed --exit-code 10
  # Findings exit 10, not 1: Trivy's own fatal errors exit 1 and must never be read as "findings".
  case $? in
    0) echo "Trivy: nothing found in $image." ;;
    10) echo "Trivy: FINDINGS in $image (above)."; findings=1 ;;
    *) echo "INCOMPLETE: Trivy could not run on $image." >&2; incomplete=1 ;;
  esac
  rm -f "$workdir/image.tar"
done

printf '\n=== Summary ===\n'
[ "$findings" -ne 0 ] && echo "FINDINGS were reported above: read them first."
if [ "$incomplete" -ne 0 ]; then
  echo "INCOMPLETE: at least one image was not scanned. Do not read this as a pass."
  exit 2
fi
[ "$findings" -ne 0 ] && exit 1
echo "No findings in any image."
