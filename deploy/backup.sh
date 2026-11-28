#!/bin/sh
# Database backup: nightly from the cron service (deploy/crontab) and before every
# auto-deploy. Runs inside the cron container. See docs/deploy.md "Backups".
# BACKUP_PREDEPLOY=<sha>: also write predeploy.dump + predeploy.sha (the rollback restores it
# only when the sha is the release being deployed; docs/adr/004-rollback-restores-db.md).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck source-path=SCRIPTDIR source=hc.sh
. "$here/hc.sh"

dir=${BACKUP_DIR:-/var/backups/sharelo}
keep=${BACKUP_KEEP:-14}
predeploy=${BACKUP_PREDEPLOY:-}
hc_url=${HC_BACKUP_URL:-}
day=$(date -u +%F)
file="$dir/sharelo-$day.dump"
partial="$dir/.sharelo-$day.dump.partial"
summary=""
last_error=""

fail() {
  last_error=$1
  echo "backup.sh: $1" >&2
  exit "${2:-1}"
}

# A half-written file must never sit next to good ones, whatever step fails; the ping reports
# the outcome with the script's own exit code.
on_exit() {
  rc=$?
  rm -f "$partial" "$dir/.predeploy.dump.partial" "$dir/.predeploy.sha.partial"
  if [ "$rc" -eq 0 ]; then
    hc_ping "$hc_url" "" "$summary"
  else
    hc_ping "$hc_url" /fail "${last_error:-exit $rc}"
  fi
  exit "$rc"
}
trap on_exit EXIT
hc_ping "$hc_url" /start

if [ -z "${DATABASE_URL:-}" ]; then
  fail "DATABASE_URL is missing or empty" 2
fi

mkdir -p "$dir"
if [ -n "$predeploy" ]; then
  # Gone before the dump starts: a failure below leaves no pre-deploy dump, never an old one.
  rm -f "$dir/predeploy.dump" "$dir/predeploy.sha"
fi

pg_dump --format=custom --no-owner --file "$partial" "$DATABASE_URL" ||
  fail "pg_dump failed; no backup written"
# Readable as an archive, not just non-empty: restore.sh relies on the same check.
pg_restore --list "$partial" >/dev/null ||
  fail "the dump is not a readable archive; no backup written"
# Same name for a second run on one day: the later dump replaces the earlier atomically.
mv -f "$partial" "$file"

if [ -n "$predeploy" ]; then
  { cp "$file" "$dir/.predeploy.dump.partial" && mv -f "$dir/.predeploy.dump.partial" "$dir/predeploy.dump"; } ||
    fail "could not write predeploy.dump"
  # The marker is written last: present and equal to the release means the dump is this run's.
  { printf '%s\n' "$predeploy" >"$dir/.predeploy.sha.partial" &&
    mv -f "$dir/.predeploy.sha.partial" "$dir/predeploy.sha"; } ||
    fail "could not write predeploy.sha"
fi

# Name order is age order (YYYY-MM-DD); only files of exactly this shape are ever removed.
find "$dir" -maxdepth 1 -type f -name 'sharelo-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].dump' -print0 |
  sort -rz | tail -zn +"$((keep + 1))" | xargs -0r rm -f --

if [ -n "${BACKUP_REMOTE:-}" ]; then
  rclone copy "$file" "$BACKUP_REMOTE" ||
    fail "rclone copy to $BACKUP_REMOTE failed; local copy kept at $file"
fi
summary="backup: $file ($(wc -c <"$file") bytes)${BACKUP_REMOTE:+, copied to $BACKUP_REMOTE}"
echo "$summary"
