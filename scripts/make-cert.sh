#!/usr/bin/env bash
# Make a self-signed certificate and key for the site's HTTPS (the container serves TLS).
#
#   ./scripts/make-cert.sh <folder> <lan-ip-or-name> [days]
#   e.g.  ./scripts/make-cert.sh /etc/uk-vote-map/certs 192.0.2.10
#
# Writes <folder>/app.crt and <folder>/app.key (then set TLS_CERT_DIR=<folder> in .env). It never overwrites an existing key or
# certificate, and never uses sudo: a step that needs it (creating a folder under /etc, letting the container read the key) is
# printed for you to run. Every folder it creates is mode 755 (the container's user must be able to enter it). Valid 3650 days
# unless you say otherwise.
#
# The certificate is self-signed, so the reverse proxy can only check it if it is given a copy: put app.crt on the proxy machine and
# let deploy/nginx-gateway-uk-vote-map.conf verify against it (proxy_ssl_verify on). Besides the address or name you give, every
# certificate carries the fixed name uk-vote-map.internal (".internal" is reserved for private networks), which that example
# names in proxy_ssl_name: matching a name works the same on every Nginx and OpenSSL version, matching an address does not.
# A certificate made by an earlier version has no such name: make a new one (move the old files away first) and copy it over.
# Exit codes: 0 made; 1 refused or openssl failed (nothing is left behind: no key, no certificate, no folder it created);
# 2 bad arguments or no openssl.
set -uo pipefail

usage() { echo "usage: $0 <folder> <lan-ip-or-name> [days]" >&2; exit 2; }
[ "$#" -ge 2 ] && [ "$#" -le 3 ] || usage
dir="$1"; name="$2"; days="${3:-3650}"
# A plain path only: with . or .. parts the checks below (an existing key, which folders this run creates and so may remove on a
# failure) could look at a different folder from the one used; a leading - would be read as an option.
case "/$dir/" in
  */./*|*/../*) echo "give the folder without . or .. parts (for example /etc/uk-vote-map/certs), not '$dir'" >&2; exit 2 ;;
esac
case "$dir" in
  -*) echo "give the folder without a leading - (a path such as /etc/uk-vote-map/certs), not '$dir'" >&2; exit 2 ;;
esac

command -v openssl >/dev/null 2>&1 || { echo "openssl is not installed (apt install openssl)" >&2; exit 2; }
[[ "$days" =~ ^[1-9][0-9]*$ ]] || { echo "days must be a positive whole number, not '$days'" >&2; exit 2; }
fixed_name="uk-vote-map.internal"   # in every certificate; the proxy example's proxy_ssl_name (a test keeps them equal)
if [[ "$name" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
  san="IP:$name,DNS:$fixed_name"
elif [[ "$name" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
  san="DNS:$name"
  [ "$name" = "$fixed_name" ] || san="$san,DNS:$fixed_name"
else
  echo "'$name' is neither an IPv4 address nor a plain host name" >&2; exit 2
fi

for f in "$dir/app.key" "$dir/app.crt"; do
  [ -e "$f" ] && { echo "$f already exists: not overwriting it (move it away first)" >&2; exit 1; }
done

# A path as a shell word, for the commands printed for you to copy (the same quoting as Python's shlex.quote).
quote() {
  if [[ "$1" =~ ^[A-Za-z0-9@%+=:,./_-]+$ ]]; then printf '%s' "$1"; else printf "'%s'" "${1//\'/\'\"\'\"\'}"; fi
}

# The topmost folder this run creates (empty if the folder exists), so a failure can remove exactly what was made.
top=""
if [ ! -d "$dir" ]; then
  top="$dir"; parent="$(dirname "$dir")"
  while [ ! -d "$parent" ]; do top="$parent"; parent="$(dirname "$parent")"; done
  # The container's user (101) is not you: it must be able to ENTER the folder and every new folder above it (mode 755). What
  # protects the key is the key's own mode.
  if ! (umask 022 && mkdir -p "$dir"); then
    echo "could not create $dir. If it is under a system folder such as /etc, create it first (it is the one step that needs sudo):" >&2
    echo "  sudo install -d -m 755 -o \"\$USER\" $(quote "$dir")" >&2
    exit 1
  fi
fi
umask 077
if ! output="$(openssl req -x509 -newkey rsa:3072 -nodes -days "$days" -keyout "$dir/app.key" -out "$dir/app.crt" \
       -subj "/CN=$name" -addext "subjectAltName=$san" 2>&1)"; then
  rm -f "$dir/app.key" "$dir/app.crt"
  if [ -n "$top" ]; then            # remove the folders made above, innermost first (rmdir only removes empty ones)
    d="$dir"
    while rmdir "$d" 2>/dev/null && [ "$d" != "$top" ]; do d="$(dirname "$d")"; done
  fi
  echo "$output" >&2
  echo "openssl failed; nothing was left behind" >&2
  exit 1
fi
chmod 644 "$dir/app.crt"

key="$(quote "$dir/app.key")"
cat <<MSG
Made $dir/app.crt and $dir/app.key (valid $days days, name $san).

One step is left, and it needs sudo: the container runs as user 101 and must be able to read the key.
  sudo chown root:101 $key && sudo chmod 640 $key
Then set TLS_CERT_DIR=$(quote "$dir") in .env. Every folder above it must be enterable by others too (/etc/... is; a private home
folder is not).
MSG
