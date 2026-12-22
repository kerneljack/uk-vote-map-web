#!/usr/bin/env bash
# One-time (and safe to repeat) setup on a new machine.
#
#   ./scripts/setup.sh            check everything, create .venv and install the pinned Python packages
#   ./scripts/setup.sh --apt      also OFFER to install missing system packages with apt (shows the exact command, asks first)
#   ./scripts/setup.sh --apt --yes   the same without the question
#
# What you actually need depends on what you want to do:
#   * VIEW the site ................ python3 only (./scripts/serve.sh) plus the generated data in site/data
#   * REBUILD the data ............. python3 + the packages this script installs + the downloaded sources
#   * RUN THE TESTS ................ the above + Node 22+ (JavaScript and browser tests) + Chromium (browser tests)
#   * RUN THE SECURITY SCAN ........ Docker (for Trivy)
# Nothing is installed with sudo unless you pass --apt. Python packages come ONLY from requirements.txt, which pins
# exact versions AND hashes (pip refuses anything that does not match), for Linux aarch64 with CPython 3.13.

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

use_apt=0; assume_yes=0
for arg in "$@"; do
  case "$arg" in
    --apt) use_apt=1 ;;
    --yes) assume_yes=1 ;;
    -h|--help) sed -n '2,16p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown option: $arg (try --help)" >&2; exit 2 ;;
  esac
done

problems=0
warnings=0
apt_packages=()
ok()   { printf '  [ok]    %s\n' "$*"; }
warn() { printf '  [warn]  %s\n' "$*"; warnings=$((warnings + 1)); }
bad()  { printf '  [FAIL]  %s\n' "$*"; problems=$((problems + 1)); }
section() { printf '\n== %s ==\n' "$1"; }

# ---------------------------------------------------------------- machine and Python
section "Machine and Python"
machine="$(uname -sm)"
if [ "$machine" = "Linux aarch64" ]; then
  ok "$machine (the platform the pinned package hashes are for)"
else
  warn "$machine: requirements.txt pins hashes for Linux aarch64, so the package install below will be refused here. Ask for the hashes to be redone for this machine; do NOT remove --require-hashes."
fi

python_ok=0
if command -v python3 >/dev/null 2>&1; then
  pyver="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
  if [ "$pyver" = "3.13" ]; then
    ok "python3 $pyver"
    python_ok=1
  else
    bad "python3 is $pyver but requirements.txt pins CPython 3.13 packages. Install Python 3.13, or ask for the hashes to be redone for $pyver."
  fi
else
  bad "python3 is not installed (Raspberry Pi OS: sudo apt install python3)."
fi

venv_ok=0
if [ "$python_ok" -eq 1 ]; then
  if python3 -c 'import venv, ensurepip' >/dev/null 2>&1; then
    ok "python3 can make virtual environments"
    venv_ok=1
  else
    bad "python3 cannot make virtual environments: install python3-venv (sudo apt install python3-venv)."
    apt_packages+=("python3-venv")
  fi
fi

# ---------------------------------------------------------------- optional tools
section "Tools for tests and scans (the site itself does not need them)"
if command -v node >/dev/null 2>&1; then
  node_major="$(node --version | sed 's/^v//; s/\..*//')"
  if [ "${node_major:-0}" -ge 22 ] 2>/dev/null; then
    ok "node $(node --version)"
  else
    warn "node $(node --version) is too old: the JavaScript and browser tests need Node 22 or newer. Install it from nodejs.org (verify the checksum) or nvm; apt usually has an older one."
  fi
else
  warn "node is not installed: needed only for the JavaScript and browser tests (Node 22 or newer, from nodejs.org or nvm)."
fi

chrome=""
for candidate in "${CHROME_BIN:-}" "$(command -v chromium 2>/dev/null)" "$(command -v chromium-browser 2>/dev/null)" \
                 "$(command -v google-chrome 2>/dev/null)" "$(command -v google-chrome-stable 2>/dev/null)"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then chrome="$candidate"; break; fi
done
if [ -n "$chrome" ]; then
  ok "Chromium found: $chrome"
else
  warn "no Chromium or Chrome found: needed only for the browser tests (sudo apt install chromium, or set CHROME_BIN=/path/to/chrome)."
  if apt-cache show chromium >/dev/null 2>&1; then apt_packages+=("chromium"); elif apt-cache show chromium-browser >/dev/null 2>&1; then apt_packages+=("chromium-browser"); fi
fi

if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    ok "docker is installed and usable (for the Trivy scan)"
  else
    warn "docker is installed but this user cannot use it: run the scan with sudo, or add yourself to the docker group."
  fi
else
  warn "docker is not installed: needed only for the Trivy part of ./scripts/security-scan.sh (sudo apt install docker.io)."
  apt_packages+=("docker.io")
fi

# ---------------------------------------------------------------- optional apt step
if [ "$use_apt" -eq 1 ] && [ "${#apt_packages[@]}" -gt 0 ]; then
  section "System packages (apt)"
  echo "  The missing ones that apt can supply:  ${apt_packages[*]}"
  echo "  Command:  sudo apt-get install -y ${apt_packages[*]}"
  answer="n"
  if [ "$assume_yes" -eq 1 ]; then answer="y"; else read -r -p "  Run it? [y/N] " answer; fi
  if [ "$answer" = "y" ] || [ "$answer" = "Y" ]; then
    if sudo apt-get install -y "${apt_packages[@]}"; then
      echo "  Installed. Re-checking..."
      exec "$0"
    else
      bad "apt-get failed (see its output above)."
    fi
  else
    echo "  Skipped. Nothing was installed."
  fi
elif [ "${#apt_packages[@]}" -gt 0 ]; then
  echo
  echo "  (apt could supply: ${apt_packages[*]}. Run  ./scripts/setup.sh --apt  to be offered that.)"
fi

# ---------------------------------------------------------------- Python environment
section "Python environment (.venv, hash-pinned packages)"
if [ "$venv_ok" -eq 1 ]; then
  have_packages() { "$ROOT/.venv/bin/python" -c 'import pyproj, shapely, numpy, certifi' >/dev/null 2>&1; }
  if [ -x "$ROOT/.venv/bin/python" ] && have_packages; then
    ok ".venv already has the pinned packages"
  else
    [ -d "$ROOT/.venv" ] || python3 -m venv "$ROOT/.venv"
    if "$ROOT/.venv/bin/python" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r "$ROOT/requirements.txt"; then
      if have_packages; then ok "installed the pinned packages into .venv"; else bad "installed, but the packages cannot be imported"; fi
    else
      bad "the pinned install failed (see pip's message above). If it says the hashes do not match, do NOT work around it: it means a file differs from the one that was verified."
    fi
  fi

  if have_packages; then
    if output="$(PYTHONPATH="$ROOT/src" "$ROOT/.venv/bin/python" -m unittest discover -s tests 2>&1)"; then
      ok "the Python tests pass here: $(echo "$output" | tail -3 | tr '\n' ' ')"
    else
      echo "$output" | tail -15
      bad "the Python tests FAIL on this machine"
    fi
  fi
else
  warn "skipped: needs a working python3 with venv (see above)"
fi

# ---------------------------------------------------------------- the data
section "Map data"
if [ -f "$ROOT/site/data/meta.json" ]; then
  ok "site/data exists: $(python3 -I -c 'import json, sys; print("data as of", json.load(open(sys.argv[1]))["as_of"])' "$ROOT/site/data/meta.json" 2>/dev/null || echo present)"
else
  warn "site/data does not exist, so the site would show 'Could not load the map data'. Either copy site/data from the machine that built it,"
  warn "or download the source files into data/samples/ (see DATA-SOURCES.md) and run ./scripts/build.sh."
fi

# ---------------------------------------------------------------- summary
section "Summary"
if [ "$problems" -eq 0 ]; then
  echo "  Ready. $warnings warning(s): warnings only mean some optional tools are missing."
  echo "  Next:  ./scripts/serve.sh            start the site (127.0.0.1:8765)"
  echo "         ./scripts/test-all.sh         run every test"
  echo "         ./scripts/security-scan.sh    run the security scan"
  exit 0
fi
echo "  $problems problem(s) above must be fixed first."
exit 1
