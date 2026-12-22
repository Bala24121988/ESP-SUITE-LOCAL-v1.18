#!/bin/bash
# esp-deploy: put the latest pushed code live on workspace.mssketch.com in one command.
#
#   esp-deploy            pull, build a verified release, back up, switch, check (auto-rollback on failure)
#   esp-deploy rollback   go back to the release that was live before the last deploy
#   esp-deploy status     show which release is live
#
# Install once on the server:
#   install -m 700 /opt/esp-suite-source/deploy/esp-deploy.sh /usr/local/bin/esp-deploy
set -euo pipefail

BRANCH="${ESP_BRANCH:-12212026}"
SOURCE=/opt/esp-suite-source
RELEASES=/opt/esp-workspace
SERVICE=esp-commercial-workspace.service
DROPINS=/etc/systemd/system/$SERVICE.d
LIVE=$DROPINS/zzzz-live.conf            # sorts after every older drop-in, so it wins
PREVIOUS=$DROPINS/zzzz-live.previous    # not *.conf, so systemd ignores it
URL=https://workspace.mssketch.com/login

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nFAILED: %s\n' "$*" >&2; exit 1; }
live_dir() { systemctl show -p WorkingDirectory --value "$SERVICE"; }
data_dir() { systemctl show -p ExecStart --value "$SERVICE" | grep -o -- '--data-dir [^ ;]*' | head -1 | cut -d' ' -f2; }

healthy() {  # healthy RELEASE_DIR -> service up, page 200, stylesheet from that release
  local expected served
  sleep 5
  systemctl is-active --quiet "$SERVICE" || return 1
  [ "$(curl -s -o /dev/null -w '%{http_code}' "$URL")" = 200 ] || return 1
  expected=$(sha256sum "$1/static/admin.css" | cut -c1-16)
  served=$(curl -s "$URL" | grep -o 'admin.css?v=[0-9a-f]*' | head -1 | cut -d= -f2)
  [ "$expected" = "$served" ]
}

switch_back() {
  if [ -f "$PREVIOUS" ]; then mv -f "$PREVIOUS" "$LIVE"; else rm -f "$LIVE"; fi
  systemctl daemon-reload
  systemctl restart "$SERVICE"
}

case "${1:-deploy}" in
  status)
    echo "Live release: $(live_dir)"
    systemctl is-active "$SERVICE"
    exit 0 ;;
  rollback)
    [ -f "$LIVE" ] || fail "Nothing deployed by esp-deploy to roll back."
    say "Rolling back from $(live_dir)"
    switch_back
    sleep 5
    echo "Live release: $(live_dir) ($(systemctl is-active "$SERVICE"))"
    exit 0 ;;
  deploy) ;;
  *) fail "Use: esp-deploy [status|rollback]" ;;
esac

say "Pulling $BRANCH"
git -C "$SOURCE" pull --ff-only origin "$BRANCH"
commit=$(git -C "$SOURCE" rev-parse --short HEAD)
name="git-$commit"
new="$RELEASES/$name"
current=$(live_dir)
data=$(data_dir)
[ -n "$current" ] && [ -d "$current" ] || fail "Cannot find the live release folder."
[ -n "$data" ] && [ -d "$data" ] || fail "Cannot find the live data folder."
echo "Commit $commit: $(git -C "$SOURCE" log -1 --format=%s)"
[ "$current" != "$new" ] || { echo "Already live. Nothing to do."; exit 0; }

say "Building and verifying the release package"
zip="/root/esp-$name.zip"
rm -f "$zip" "$zip.sha256"
(cd "$SOURCE/esp-suite" && python3 -B build_candidate.py "$zip") >/dev/null || fail "Build failed (source checksum mismatch?). Live site untouched."
rm -rf "$new"
mkdir -p "$new"
(cd "$new" && unzip -q "$zip" && sha256sum -c --quiet PACKAGE_SHA256SUMS) || fail "Package check failed. Live site untouched."
chown -R --reference="$current" "$new"

say "Backing up customer data (site offline for a few seconds)"
backup="/root/before-$name-$(date -u +%Y%m%dT%H%M%SZ).sqlite"
systemctl stop "$SERVICE"
trap 'systemctl is-active --quiet "$SERVICE" || systemctl start "$SERVICE"' EXIT  # never leave the site down
if ! (cd "$current" && python3 -B suite.py --data-dir "$data" --backup "$backup"); then
  chown -R --reference="$data/.esp-suite.lock" "$data/"
  systemctl start "$SERVICE"
  fail "Backup failed. Restarted the previous release; nothing changed."
fi
chmod 600 "$backup"
chown -R --reference="$data/.esp-suite.lock" "$data/"

say "Switching to $name"
source_dropin=$( [ -f "$LIVE" ] && echo "$LIVE" || grep -l "^WorkingDirectory=$current\$" "$DROPINS"/*.conf 2>/dev/null | sort | tail -1 || true )
[ -n "$source_dropin" ] || { systemctl start "$SERVICE"; fail "Cannot find the live drop-in. Restarted the previous release."; }
tmp=$(mktemp)
sed "s#^WorkingDirectory=$current\$#WorkingDirectory=$new#" "$source_dropin" > "$tmp"
if [ -f "$LIVE" ]; then cp -f "$LIVE" "$PREVIOUS"; else rm -f "$PREVIOUS"; fi
mv -f "$tmp" "$LIVE"
chmod 644 "$LIVE"
systemctl daemon-reload
systemctl restart "$SERVICE"

say "Checking the live site"
if healthy "$new"; then
  echo "LIVE: $name ($(git -C "$SOURCE" log -1 --format=%s))"
  echo "Backup: $backup"
  echo "Undo with: esp-deploy rollback"
else
  echo "Health check failed. Switching back to $current" >&2
  switch_back
  fail "Deploy rolled back. Previous release is live again. Backup: $backup"
fi
