#!/usr/bin/env bash
# Deploy the current commit on the server:  git pull -> scan the source -> build the web image (tagged with the commit) ->
# scan that image -> up -d. Run it from anywhere inside the repository on the server, as a user who may run docker.
#
#   ./deploy.sh              # the checks, then build, then (only if they passed) start
#   ./deploy.sh --scan-only  # the checks and the build, but do NOT start: for looking at the results first
#   ./deploy.sh --allow-image-findings
#                            # run BOTH scans, show every finding, and deploy even if the image scan reports findings. The
#                            # source scan still runs and still blocks; a scanner that could not run (exit 2) still blocks
#   ./deploy.sh --no-scan    # skip both scans (an emergency only: you are deploying unchecked code and an unscanned image)
#
# The checks are the gate, in this order. A failure stops the deploy and leaves the running version untouched:
#   1. scripts/security-scan.sh   the source: vendored-file hashes, known advisories, Trivy, optionally Gitleaks (BEFORE anything is built)
#   2. the Docker build           the nginx config check, inside the image build
#   3. scripts/scan-image.sh      the built web image's OS packages (BEFORE the container is started or replaced)
# A scanner that could not run (exit 2) blocks the deploy just as findings (exit 1) do: an incomplete scan is never a pass.
#
# The image tag is the git commit, so the previous version is still on the server afterwards and rolling back needs no rebuild;
# the command to do it is printed at the end. Only the web image is built and started: the map data lives outside the image
# (SITE_OUT in .env), so a new build of the data never needs this script, and the `tools` image is only built when you rebuild
# the data (see README.md). Nothing here uses sudo or removes anything.
set -euo pipefail
# This script's own absolute path, taken before changing directory: it starts itself again after the pull.
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$SELF")"

die() { echo "deploy: $*" >&2; exit 1; }
# A command to print for the user: complete (it changes to this checkout first, quoted for pasting), so it works from any folder.
here_cmd() { printf 'cd %q && %s' "$PWD" "$1"; }

# --- env_file_value: identical in deploy.sh and scripts/install-firewall.sh (a test compares them) ---
# A value from a .env file, read the way Docker Compose reads it and never executed: the last NAME=... line; quotes around the
# value are removed; an unquoted value ends where whitespace and a '#' start a comment, and loses surrounding spaces.
env_file_value() { # $1 = the .env file, $2 = the name
  local line value
  line="$(grep -E "^$2=" "$1" 2>/dev/null | tail -n1)" || true
  value="${line#*=}"
  case "$value" in
    \"*\"*) value="${value#\"}"; value="${value%%\"*}" ;;
    \'*\'*) value="${value#\'}"; value="${value%%\'*}" ;;
    *)      value="$(printf '%s' "$value" | sed -e 's/[[:space:]]#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')" ;;
  esac
  printf '%s\n' "$value"
}
# --- end env_file_value ---

SCAN=yes
START=yes
PULLED=no
ALLOW_IMAGE_FINDINGS=no
for arg in "$@"; do
  case "$arg" in
    --pulled)    PULLED=yes ;;   # internal: this run already updated the code (see below)
    --no-scan)   SCAN=no ;;
    --scan-only) START=no ;;
    --allow-image-findings) ALLOW_IMAGE_FINDINGS=yes ;;
    -h|--help)   sed -n '2,/^set -euo/p' "$SELF" | sed '$d'; exit 0 ;;
    *)           die "unknown option '$arg' (use --scan-only, --allow-image-findings or --no-scan)" ;;
  esac
done

[[ -f .env ]] || die "no .env. Copy .env.example to .env and fill it in (see README.md, 'Running it in Docker')."
# .env is READ, never executed: sourcing it would run whatever it contains as this user. Docker Compose parses it itself; this
# script needs only TLS_CERT_DIR and SITE_OUT. A .env that other users can change is refused: it decides what runs.
env_mode="$(stat -c '%a' .env)"
if (( (8#$env_mode & 8#022) != 0 )); then die ".env can be changed by other users (mode $env_mode). Run:  $(here_cmd 'chmod 600 .env')"; fi
TLS_CERT_DIR="$(env_file_value .env TLS_CERT_DIR)"
SITE_OUT="$(env_file_value .env SITE_OUT)"
[[ -r "${TLS_CERT_DIR:-/nonexistent}/app.crt" ]] || die "TLS_CERT_DIR must contain app.crt and app.key (checked: ${TLS_CERT_DIR:-unset}/app.crt). Make them with scripts/make-cert.sh."
[[ -e "${TLS_CERT_DIR}/app.key" ]] || die "missing ${TLS_CERT_DIR}/app.key"
data_dir="${SITE_OUT:-./data/site}/data"
if [[ ! -f "${data_dir}/meta.json" ]]; then
  echo "warning: no map data at ${data_dir}/meta.json, so the page will say it could not load the map data." >&2
  echo "         Copy a build in or make one (README.md, 'Running it in Docker')." >&2
fi

if [[ "$PULLED" == no ]]; then
  echo "== Updating the code"
  git pull --ff-only
  # Bash reads a script as it runs, so a pull that changed this very file could leave a mix of old and new lines running:
  # start again from the updated file instead (it skips the pull this time).
  exec bash "$SELF" --pulled "$@"
fi

# The firewall service (scripts/install-firewall.sh) runs a root-owned COPY of scripts/firewall.sh: say so if this pull changed the
# script, because until the installer is run again the service still enforces the old rules. (SBIN_DIR is the installer's test hook.)
firewall_copy="${SBIN_DIR:-/usr/local/sbin}/uk-vote-map-firewall"
if [[ -f "$firewall_copy" && -f scripts/firewall.sh ]] && ! cmp -s scripts/firewall.sh "$firewall_copy"; then
  echo "note: scripts/firewall.sh differs from the installed copy the firewall service runs. Update it with:  $(here_cmd 'sudo scripts/install-firewall.sh')" >&2
fi

TAG="$(git rev-parse --short=12 HEAD)"
if [[ -n "$(git status --porcelain -- .)" ]]; then
  TAG="${TAG}-dirty"
  echo "warning: the working tree has uncommitted changes; the image is tagged ${TAG}." >&2
fi
PREVIOUS="$(docker inspect --format '{{.Config.Image}}' uk-vote-map 2>/dev/null | sed 's/^.*://' || true)"
export IMAGE_TAG="$TAG"

# Run a scanner. Exit 1 = findings, exit 2 = it could not run: both stop the deploy, with the reason and the way round it.
gate() { # $1 = what is checked, $2... = the command
  local what="$1" rc=0
  shift
  "$@" || rc=$?
  [[ $rc -eq 0 ]] && return 0
  # Only the image scan's FINDINGS (exit 1) may be let through, and only when asked for. A scanner that could not run (exit 2) and
  # every failure of the source scan still stop the deploy.
  if [[ $rc -eq 1 && "$GATE_MAY_PASS_FINDINGS" == yes ]]; then
    echo "warning: the $what reported findings (read them above); continuing because of --allow-image-findings." >&2
    return 0
  fi
  local why="it reported findings" ways="$(here_cmd './deploy.sh --no-scan')  (skips BOTH scans)"
  if [[ $rc -ne 1 ]]; then
    why="it could not run (exit $rc), which is never a pass"
  elif [[ "$what" == "image scan" ]]; then
    ways="$(here_cmd './deploy.sh --allow-image-findings')  (the findings only: the source scan still runs), or  $ways"
  fi
  die "the $what did not pass ($why), so $GATE_EFFECT. Read the output above. To deploy anyway, knowing the risk:  $ways"
}
GATE_MAY_PASS_FINDINGS=no

if [[ "$SCAN" == yes ]]; then
  echo "== Checking the source (advisories, vendored files, Trivy)"
  GATE_EFFECT="nothing was built or started (the running version is untouched)"
  gate "source scan" scripts/security-scan.sh
else
  echo "warning: --no-scan: the source scan and the image scan are SKIPPED." >&2
fi

echo "== Building uk-vote-map-web:${TAG} (the nginx config is checked inside the image build)"
# The base images are pinned by digest in the Dockerfile, so there is nothing newer for a --pull to fetch; to take a newer base,
# change the pinned digest (and the tests that name it) on purpose.
docker compose build web

if [[ "$SCAN" == yes ]]; then
  echo "== Scanning the built image (Trivy)"
  GATE_EFFECT="the new version was NOT started (the running version is untouched)"
  GATE_MAY_PASS_FINDINGS="$ALLOW_IMAGE_FINDINGS"
  gate "image scan" scripts/scan-image.sh "uk-vote-map-web:${TAG}"
fi
if [[ "$START" == no ]]; then
  echo "== Built uk-vote-map-web:${TAG}; not started (--scan-only). Start it with:  $(here_cmd "IMAGE_TAG=${TAG} docker compose up -d --no-build web")"
  exit 0
fi

echo "== Starting it"
docker compose up -d web

echo "== Waiting for it to report healthy"
status=starting
for _ in $(seq 1 "${DEPLOY_WAIT_TRIES:-45}"); do
  status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' uk-vote-map 2>/dev/null || echo missing)"
  [[ "$status" == "healthy" ]] && break
  [[ "$status" == "unhealthy" ]] && break
  sleep "${DEPLOY_WAIT_SECONDS:-2}"
done

rollback() {
  if [[ -n "$PREVIOUS" && "$PREVIOUS" != "$TAG" ]]; then
    echo "Roll back to the previous version (no rebuild):"
    echo "    $(here_cmd "IMAGE_TAG=${PREVIOUS} docker compose up -d --no-build web")"
  else
    echo "There was no earlier version running, so there is nothing to roll back to."
  fi
}

if [[ "$status" != "healthy" ]]; then
  echo "deploy: the container is '$status'. Last log lines:" >&2
  docker compose logs --tail 30 web >&2 || true
  echo "(A permission error on /certs/app.key means the key is not readable by user 101: chown root:101 and chmod 640 it. See scripts/make-cert.sh.)" >&2
  rollback >&2
  exit 1
fi

echo "== Deployed uk-vote-map-web:${TAG}"
docker compose ps
rollback
