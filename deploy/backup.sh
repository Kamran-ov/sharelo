#!/bin/sh
# Database backup: nightly from the cron service (deploy/crontab) and before every
# auto-deploy. Runs inside the cron container. See docs/deploy.md "Backups".
set -eu

if [ -z "${DATABASE_URL:-}" ]; then
  echo "backup.sh: DATABASE_URL is missing or empty" >&2
  exit 2
fi
dir=${BACKUP_DIR:-/var/backups/sharelo}
keep=${BACKUP_KEEP:-14}
day=$(date -u +%F)
file="$dir/sharelo-$day.dump"
partial="$dir/.sharelo-$day.dump.partial"

mkdir -p "$dir"
# A half-written dump must never sit next to good ones, whatever step fails.
trap 'rm -f "$partial"' EXIT

pg_dump --format=custom --no-owner --file "$partial" "$DATABASE_URL" || {
  echo "backup.sh: pg_dump failed; no backup written" >&2
  exit 1
}
# Readable as an archive, not just non-empty: restore.sh relies on the same check.
pg_restore --list "$partial" >/dev/null || {
  echo "backup.sh: the dump is not a readable archive; no backup written" >&2
  exit 1
}
# Same name for a second run on one day: the later dump replaces the earlier atomically.
mv -f "$partial" "$file"

# Name order is age order (YYYY-MM-DD); only files of exactly this shape are ever removed.
find "$dir" -maxdepth 1 -type f -name 'sharelo-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].dump' -print0 |
  sort -rz | tail -zn +"$((keep + 1))" | xargs -0r rm -f --

if [ -n "${BACKUP_REMOTE:-}" ]; then
  rclone copy "$file" "$BACKUP_REMOTE" || {
    echo "backup.sh: rclone copy to $BACKUP_REMOTE failed; local copy kept at $file" >&2
    exit 1
  }
fi
echo "backup: $file ($(wc -c <"$file") bytes)${BACKUP_REMOTE:+, copied to $BACKUP_REMOTE}"
