#!/usr/bin/env bash
# Security scan for this project. Run from anywhere: ./scripts/security-scan.sh
#
# What runs (each step says plainly if it could not run: a skipped scanner is never reported as clean):
#   1. Vendored library integrity: the MapLibre files must match the hashes we verified (a unit test).
#   2. Dependency advisories: every pinned Python package and the vendored MapLibre version are looked up in the
#      public OSV database (standard library only; sends package names and versions, nothing else).
#   3. Trivy (needs Docker): known vulnerabilities in requirements.txt, secrets committed in files, config mistakes.
#      Run from a container image pinned by version AND digest, never :latest (that tag was replaced with a
#      credential-stealing image in March 2026, GHSA-69fq-xp46-6x23).
#   4. Gitleaks (optional, only if installed): secrets anywhere in the git history.
#
# Exit code: 0 = everything that ran found nothing and nothing was skipped that should have run,
#            1 = findings, 2 = a required scanner could not run (the result is INCOMPLETE).
#
# Docker: if your user cannot talk to Docker, run this as   sudo ./scripts/security-scan.sh
# Bump the Trivy version and digest together, after comparing the digest with a second source
# (the same tag on ghcr.io/aquasecurity/trivy). Trivy downloads its own vulnerability database on first run.

set -uo pipefail

TRIVY_IMAGE="aquasec/trivy:0.76.0@sha256:2416d1f74045b57274df1a340eee6b510cacd73c66a6ccb8da092b117eb7d222"
SEVERITY="${SEVERITY:-HIGH,CRITICAL}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2
PY="python3"
[ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python"

findings=0
errors=0
section() { printf '\n=== %s ===\n' "$1"; }

# --- 1. Vendored library integrity ------------------------------------------
section "Vendored library integrity (MapLibre hashes)"
if output=$(PYTHONPATH="$ROOT/src" "$PY" -m unittest discover -s tests -p test_vendor.py 2>&1); then
  echo "Vendored files match the verified hashes."
else
  echo "$output" | tail -15
  echo "VENDORED FILES DO NOT MATCH THE VERIFIED HASHES: do not run this site until you know why." >&2
  findings=1
fi

# --- 2. Dependency advisories ------------------------------------------------
section "Dependency advisories (OSV database)"
"$PY" -I scripts/osv_check.py
rc=$?
case $rc in
  0) ;;
  1) findings=1 ;;
  *) errors=1 ;;
esac

# --- 3. Trivy ----------------------------------------------------------------
section "Trivy (vulnerabilities, secrets, misconfiguration) severity: $SEVERITY"
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    # The project is mounted read-only; the cache volume keeps Trivy's database between runs.
    docker run --rm \
      -v "$ROOT":/project:ro \
      -v trivy-cache:/root/.cache \
      "$TRIVY_IMAGE" fs /project \
        --scanners vuln,secret,misconfig \
        --severity "$SEVERITY" \
        --skip-dirs /project/data \
        --skip-dirs /project/site/data \
        --skip-dirs /project/.venv \
        --skip-dirs /project/node_modules \
        --exit-code 10
    rc=$?
    # Findings exit 10, not 1: Trivy's own fatal errors (a cache permission problem, a failed database download) exit 1, and they
    # must not be read as "findings" that someone then judges harmless.
    case $rc in
      0) echo "Trivy: nothing found." ;;
      10) echo "Trivy: FINDINGS above."; findings=1 ;;
      *) echo "Trivy: could not run (exit $rc)." >&2; errors=1 ;;
    esac
  else
    echo "Trivy: SKIPPED - Docker is installed but not usable by this user (is the daemon running? try: sudo $0)." >&2
    errors=1
  fi
elif command -v trivy >/dev/null 2>&1; then
  echo "Docker not found; using local trivy $(trivy --version | head -n1). Check it is not 0.69.4-0.69.6 (compromised)." >&2
  trivy fs "$ROOT" --scanners vuln,secret,misconfig --severity "$SEVERITY" \
    --skip-dirs "$ROOT/data" --skip-dirs "$ROOT/site/data" --skip-dirs "$ROOT/.venv" --skip-dirs "$ROOT/node_modules" --exit-code 10
  rc=$?
  case $rc in 0) ;; 10) findings=1 ;; *) echo "Trivy: could not run (exit $rc)." >&2; errors=1 ;; esac
else
  echo "Trivy: SKIPPED - neither docker nor trivy is installed (install Docker, e.g. 'sudo apt install docker.io')." >&2
  errors=1
fi

# --- 4. Gitleaks -------------------------------------------------------------
section "Gitleaks (secrets in git history)"
if [ ! -d .git ]; then
  echo "SKIPPED - not a git repository."
elif command -v gitleaks >/dev/null 2>&1; then
  gitleaks detect --source . --no-banner --redact
  rc=$?
  case $rc in 0) echo "Gitleaks: nothing found." ;; 1) findings=1 ;; *) errors=1 ;; esac
else
  echo "SKIPPED - gitleaks is not installed (optional)."
fi

section "Summary"
[ $findings -ne 0 ] && echo "FINDINGS were reported above: read them first."
if [ $errors -ne 0 ]; then
  echo "INCOMPLETE: a scanner that should have run did not (see the SKIPPED or ERROR lines above)."
  echo "Do not read this as a pass."
  exit 2
fi
[ $findings -ne 0 ] && exit 1
echo "No findings from any scanner. Everything that was meant to run, ran."
