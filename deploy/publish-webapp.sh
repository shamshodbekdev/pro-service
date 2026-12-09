#!/usr/bin/env bash
# Build the Mini App and publish it to the OpenLiteSpeed document root.
# Files are written *as the site owner* so ownership and SELinux labels match what CyberPanel set.
# Usage: deploy/publish-webapp.sh <docroot> <site-user>
#   e.g. deploy/publish-webapp.sh /home/pro-service.hosfer.com/public_html prose1357
set -euo pipefail
DOCROOT=${1:?document root required}
SITE_USER=${2:?site user required}
REPO=$(cd "$(dirname "$0")/.." && pwd)

cd "$REPO/webapp"
npm ci --no-audit --no-fund --silent
npm run -s build

backup_dir=/root/pro-service-backups
mkdir -p "$backup_dir"
tar -C "$DOCROOT" -czf "$backup_dir/public_html-$(date +%Y%m%d-%H%M%S).tgz" .
ls -1t "$backup_dir"/public_html-*.tgz | tail -n +11 | xargs -r /bin/rm -f   # keep 10

stage=$(mktemp -d)
trap '/bin/rm -rf "$stage"' EXIT
/bin/cp -r dist/. "$stage/"
/bin/cp "$REPO/deploy/openlitespeed/htaccess" "$stage/.htaccess"
chmod -R a+rX "$stage"
chmod 755 "$stage"

# --delete keeps the docroot identical to the build, except ACME challenges.
sudo -u "$SITE_USER" rsync -rlt --delete --exclude '.well-known/' "$stage/" "$DOCROOT/"
echo "published $(find "$DOCROOT" -type f | wc -l) files to $DOCROOT"
