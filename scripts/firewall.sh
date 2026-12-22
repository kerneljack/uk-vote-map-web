#!/usr/bin/env bash
# Firewall rules for the uk-vote-map web container on the machine that runs it. Docker's own rules bypass ufw, so these go in the
# DOCKER-USER chain, which Docker consults first and never rewrites: the rules live in a chain of their own that DOCKER-USER
# jumps to first.
#
#   sudo GATEWAY_IP=192.0.2.10 scripts/firewall.sh apply      # install (safe to repeat)
#   sudo scripts/firewall.sh remove                           # take the rules out again
#   sudo scripts/firewall.sh status                           # show them, with packet counts
#   GATEWAY_IP=192.0.2.10 DRY_RUN=1 scripts/firewall.sh apply # print what it would do, change nothing
#
# Normally you do not run this by hand: scripts/install-firewall.sh installs it as a service that survives reboots and Docker
# restarts (see README.md, "Firewall").
#
# What "apply" enforces, in one chain (UKVOTEMAP) that DOCKER-USER jumps to first:
#   1. replies to connections that are already open are let through,
#   2. traffic inside the container's own network is let through,
#   3. OUTBOUND: anything else leaving the container's network for another machine is dropped (the site never calls out). The
#      chain sees forwarded traffic only: a connection from the container to this machine itself is not filtered by it,
#   4. INBOUND: new connections to the container's port are accepted only from the reverse proxy (GATEWAY_IP),
#   5. anything else trying to enter the container's network is dropped (other LAN hosts, other ports).
# Connections from this machine itself (for example `curl -k https://<PI_LAN_IP>:8088/` to test) do not pass through this chain and
# keep working.
#
# THE PORT IS THE CONTAINER'S, not the published one: DOCKER-USER sees a forwarded packet after Docker has mapped the published
# port (APP_PORT, 8088) to the container's (8443), so the rule names 8443. A rule for 8088 would block the proxy.
set -euo pipefail

CHAIN="UKVOTEMAP"
BRIDGE="${BRIDGE:-br-ukvotemap}"   # fixed in docker-compose.yml (networks.ukvotemap.driver_opts); a test keeps them equal
PORT="${CONTAINER_PORT:-8443}"     # the port Nginx listens on inside the container (deploy/nginx-docker.conf); a test keeps them equal
GATEWAY_IP="${GATEWAY_IP:-}"
DRY_RUN="${DRY_RUN:-}"

run() {
  if [[ -n "$DRY_RUN" ]]; then
    printf '+ %s\n' "$*"
  else
    "$@"
  fi
}

# Quiet check: does this iptables rule already exist?
exists() {
  if [[ -n "$DRY_RUN" ]]; then return 1; fi
  iptables -C "$@" 2>/dev/null
}

need_gateway() {
  if [[ -z "$GATEWAY_IP" ]]; then
    echo "Set GATEWAY_IP to the reverse proxy machine's LAN address, e.g.  GATEWAY_IP=192.0.2.10 $0 apply" >&2
    exit 2
  fi
  # a plain IPv4 address (each part 0-255): the chain compares it as the connection's source
  if ! [[ "$GATEWAY_IP" =~ ^((25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])\.){3}(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])$ ]]; then
    echo "GATEWAY_IP must be an IPv4 address (got '$GATEWAY_IP')." >&2
    exit 2
  fi
  if ! [[ "$PORT" =~ ^[0-9]{1,5}$ ]] || (( 10#$PORT < 1 || 10#$PORT > 65535 )); then
    echo "CONTAINER_PORT must be a port number from 1 to 65535 (got '$PORT')." >&2
    exit 2
  fi
}

require_root() {
  if [[ -z "$DRY_RUN" && "$(id -u)" -ne 0 ]]; then
    echo "Run as root (sudo)." >&2
    exit 1
  fi
}

apply() {
  need_gateway
  require_root
  if [[ -z "$DRY_RUN" ]] && ! iptables -nL DOCKER-USER >/dev/null 2>&1; then
    echo "The DOCKER-USER chain does not exist: start Docker first." >&2
    exit 1
  fi

  # (Re)create our chain empty, then fill it; the jump from DOCKER-USER is added once, at the top.
  if [[ -n "$DRY_RUN" ]] || ! iptables -nL "$CHAIN" >/dev/null 2>&1; then
    run iptables -N "$CHAIN"
  else
    run iptables -F "$CHAIN"
  fi
  run iptables -A "$CHAIN" -i "$BRIDGE" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  run iptables -A "$CHAIN" -i "$BRIDGE" -o "$BRIDGE" -j RETURN
  run iptables -A "$CHAIN" -i "$BRIDGE" -j DROP
  run iptables -A "$CHAIN" -o "$BRIDGE" -p tcp --dport "$PORT" -s "$GATEWAY_IP" -j RETURN
  run iptables -A "$CHAIN" -o "$BRIDGE" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  run iptables -A "$CHAIN" -o "$BRIDGE" -j DROP

  if ! exists DOCKER-USER -j "$CHAIN"; then
    run iptables -I DOCKER-USER 1 -j "$CHAIN"
  fi
  echo "uk-vote-map firewall: inbound to container port $PORT only from $GATEWAY_IP; outbound from $BRIDGE blocked."
}

remove() {
  require_root
  while exists DOCKER-USER -j "$CHAIN"; do
    run iptables -D DOCKER-USER -j "$CHAIN"
  done
  if [[ -n "$DRY_RUN" ]] || iptables -nL "$CHAIN" >/dev/null 2>&1; then
    run iptables -F "$CHAIN"
    run iptables -X "$CHAIN"
  fi
  echo "uk-vote-map firewall rules removed."
}

status() {
  require_root
  iptables -nvL DOCKER-USER
  iptables -nvL "$CHAIN" 2>/dev/null || echo "(chain $CHAIN does not exist: rules are not installed)"
}

case "${1:-}" in
  apply) apply ;;
  remove) remove ;;
  status) status ;;
  *)
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//' >&2
    exit 2
    ;;
esac
