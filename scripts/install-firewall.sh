#!/usr/bin/env bash
# Installs the firewall rules (scripts/firewall.sh) as a systemd service, so they are set up at boot and again whenever Docker
# restarts.
#
#   sudo scripts/install-firewall.sh                      # GATEWAY_IP is read from .env
#   sudo scripts/install-firewall.sh --gateway 192.0.2.10 # or name the reverse proxy machine's LAN address
#   scripts/install-firewall.sh --dry-run                 # show what would be written, change nothing
#
# What it does: copies scripts/firewall.sh to /usr/local/sbin/uk-vote-map-firewall (owned by root), writes
# deploy/uk-vote-map-firewall.service to /etc/systemd/system, writes GATEWAY_IP as a drop-in
# (/etc/systemd/system/uk-vote-map-firewall.service.d/10-uk-vote-map.conf), reloads systemd and enables the service now and at boot.
# Safe to repeat: run it again after a `git pull` that changes scripts/firewall.sh (deploy.sh says so when the copy is out of date).
# To undo: sudo systemctl disable --now uk-vote-map-firewall (this also removes the rules) and delete the files it names.
#
# Why a copy: the service runs as root, and the checkout belongs to an ordinary user (and to anything running as that user), so root
# must not run a file from it. .env is only READ, never run, and the address is validated before anything is written.
# Testing hooks: SYSTEMD_DIR and SBIN_DIR (where to write) and SKIP_SYSTEMCTL=1 (no systemctl, no ownership change); with those
# set, root is not needed. SYSTEMCTL=<a program> makes the installer call that program instead of systemctl, even with
# SKIP_SYSTEMCTL=1 (the tests use a stand-in that records its calls).
set -euo pipefail

SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"
SBIN_DIR="${SBIN_DIR:-/usr/local/sbin}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dir="$here"
gateway="" dry=""

die() { echo "install-firewall: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir)       [[ $# -ge 2 ]] || die "--dir needs a folder"; dir="$2"; shift 2 ;;
    --gateway)   [[ $# -ge 2 ]] || die "--gateway needs an IPv4 address"; gateway="$2"; shift 2 ;;
    --dry-run)   dry=1; shift ;;
    -h|--help)   sed -n '2,/^set -euo/p' "$0" | sed '$d'; exit 0 ;;
    *)           die "unknown argument '$1' (see --help)" ;;
  esac
done

dir="$(cd "$dir" 2>/dev/null && pwd)" || die "no such folder: $dir"
[[ -x "$dir/scripts/firewall.sh" && -f "$dir/docker-compose.yml" && -f "$dir/deploy/uk-vote-map-firewall.service" ]] \
  || die "$dir does not look like a uk-vote-map checkout (scripts/firewall.sh, docker-compose.yml and deploy/uk-vote-map-firewall.service are expected)."
# the unit's ExecStart line is split on spaces by systemd, and the template is filled in with sed: keep these two paths plain
for plain in "$SBIN_DIR" "$SYSTEMD_DIR"; do
  [[ "$plain" =~ ^[A-Za-z0-9._/+@-]+$ ]] || die "the folder '$plain' contains a space or an unusual character; use letters, digits and . _ / + @ - only."
done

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

g="${gateway:-$(env_file_value "$dir/.env" GATEWAY_IP)}"
[[ -n "$g" && "$g" != none ]] || die "no gateway address: pass --gateway <the reverse proxy machine's LAN IP> or set GATEWAY_IP in $dir/.env."
[[ "$g" =~ ^((25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])\.){3}(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])$ ]] \
  || die "the gateway must be an IPv4 address (got '$g')."

run() { if [[ -n "$dry" ]]; then printf '+ %s\n' "$*"; else "$@"; fi; }
test_mode() { [[ -n "${SKIP_SYSTEMCTL:-}" ]]; }
if [[ -z "$dry" ]] && ! test_mode && [[ "$(id -u)" -ne 0 ]]; then die "run as root (sudo), or add --dry-run to see what would happen."; fi

firewall_bin="$SBIN_DIR/uk-vote-map-firewall"
unit="uk-vote-map-firewall.service"
dropin_dir="$SYSTEMD_DIR/$unit.d"

# A root-owned copy for the root service to run: the checkout's own file can be changed by its owner without root.
if [[ -n "$dry" ]]; then
  echo "+ install -m 0755 scripts/firewall.sh $firewall_bin (owned by root)"
  echo "+ write $SYSTEMD_DIR/$unit (from deploy/$unit; ExecStart=$firewall_bin apply)"
  echo "+ write $dropin_dir/10-uk-vote-map.conf with: GATEWAY_IP=$g"
else
  mkdir -p "$SBIN_DIR" "$SYSTEMD_DIR"
  if test_mode; then install -m 0755 "$dir/scripts/firewall.sh" "$firewall_bin"; else install -o root -g root -m 0755 "$dir/scripts/firewall.sh" "$firewall_bin"; fi
  echo "copied scripts/firewall.sh to $firewall_bin"
  sed -e "s#@FIREWALL@#$firewall_bin#g" "$dir/deploy/$unit" > "$SYSTEMD_DIR/$unit"
  chmod 644 "$SYSTEMD_DIR/$unit"
  echo "wrote $SYSTEMD_DIR/$unit"
  mkdir -p "$dropin_dir"
  chmod 755 "$dropin_dir"   # readable whatever root's umask: deploy.sh, run as the ordinary user, compares the copy with the checkout
  printf '[Service]\nEnvironment=GATEWAY_IP=%s\n' "$g" > "$dropin_dir/10-uk-vote-map.conf"
  chmod 644 "$dropin_dir/10-uk-vote-map.conf"
  echo "wrote $dropin_dir/10-uk-vote-map.conf"
fi

# Enable it for boot, then RESTART it. `enable --now` would not do: the unit is a oneshot that stays "active" after it has run, so on
# a second run (a new gateway address, a new copy of firewall.sh) `--now` starts nothing and the old rules would stay in force until
# the next reboot. A restart runs `remove` and then `apply`; the chain is empty for a few milliseconds in between.
systemctl_() {
  if [[ -n "$dry" ]]; then printf '+ systemctl %s\n' "$*"; else "${SYSTEMCTL:-systemctl}" "$@"; fi
}
if ! test_mode || [[ -n "${SYSTEMCTL:-}" ]]; then
  systemctl_ daemon-reload
  systemctl_ enable "$unit"
  systemctl_ restart "$unit" || { echo "The unit did not start: see  sudo journalctl -u $unit -n 30" >&2; exit 1; }
fi
echo "Firewall installed (reverse proxy $g). The service runs $firewall_bin, a root-owned copy of scripts/firewall.sh:"
echo "a service that runs as root must not run a file in your home folder, which anything running as you could change."
echo "Check the rules with:  sudo $firewall_bin status   (the packet counters of the UKVOTEMAP chain rise when the proxy is used)"
echo "After a git pull that changes scripts/firewall.sh, or after changing GATEWAY_IP, run this installer again: it restarts the service so the new rules apply."
