#!/usr/bin/env bash
# Insert/replace the pro-service block in an OpenLiteSpeed vhost.conf (idempotent).
# Makes a timestamped backup next to the file first and prints its path.
# Usage: apply-vhost.sh /usr/local/lsws/conf/vhosts/<DOMAIN>/vhost.conf
set -euo pipefail
VHOST=${1:?vhost.conf path required}
SNIPPET="$(dirname "$0")/pro-service.vhost.conf"
[[ -f "$VHOST" ]] || { echo "no such file: $VHOST" >&2; exit 1; }

backup="$VHOST.bak-$(date +%Y%m%d-%H%M%S)"
/bin/cp -p "$VHOST" "$backup"
echo "backup: $backup"

tmp=$(mktemp)
# Drop any previous managed block, then append the current one.
awk '/^# BEGIN pro-service$/{skip=1} !skip{print} /^# END pro-service$/{skip=0}' "$VHOST" >"$tmp"
sed -i -e :a -e '/^\n*$/{$d;N;ba' -e '}' "$tmp"  # trim trailing blank lines
printf '\n' >>"$tmp"
cat "$SNIPPET" >>"$tmp"

if cmp -s "$tmp" "$backup"; then
  echo "vhost unchanged"
  rm -f "$tmp" "$backup"
  exit 0
fi
# Write in place so owner, mode and SELinux label stay as CyberPanel set them.
cat "$tmp" >"$VHOST"
rm -f "$tmp"
echo "vhost updated: $VHOST"
