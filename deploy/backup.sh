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
# What the database held at the dump's own snapshot; verify-backup.sh needs it (ticket 068).
figures="$dir/sharelo-$day.json"
figures_partial="$dir/.sharelo-$day.json.partial"
manage="$here/../manage.py" # /app in the image; backend/ in the repository
[ -f "$manage" ] || manage="$here/../backend/manage.py"
# One copy of every receipt photo and PDF the kept backups name (ticket 070).
receipts="$dir/receipts"
no_receipts=""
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
  rm -f "$partial" "$figures_partial" "$dir/.predeploy.dump.partial" "$dir/.predeploy.sha.partial"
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

# The daily job erases receipt files only while it holds this lock: none may go between the dump
# that names it and its copy. Waiting is bounded; the dump is worth more than the lock.
if [ -n "${RECEIPTS_DIR:-}" ]; then
  mkdir -p "$RECEIPTS_DIR"
  exec 7>"$RECEIPTS_DIR/.lock"
  flock -w 600 7 || echo "backup.sh: the receipts lock is taken; going on without it" >&2
else
  no_receipts="RECEIPTS_DIR is missing or empty"
fi

# Demos (ticket 085) are schemas named demo_*: never in a backup, here and in db_figures.
# Dump and figures in one snapshot. Whatever goes wrong with the figures never costs the backup:
# exit 3 = the dump is there without them, anything else = dump again without the app.
no_figures=""
rc=0
python "$manage" db_figures --dump "$partial" --out "$figures_partial" || rc=$?
if [ "$rc" != 0 ]; then
  no_figures=", no figures"
  rm -f "$figures_partial"
  if [ "$rc" != 3 ]; then
    pg_dump --format=custom --no-owner --exclude-schema='demo_*' --file "$partial" "$DATABASE_URL" ||
      fail "pg_dump failed; no backup written"
  fi
fi
# Readable as an archive, not just non-empty: restore.sh relies on the same check.
pg_restore --list "$partial" >/dev/null ||
  fail "the dump is not a readable archive; no backup written"
# Same name on a second run in one day: the later dump replaces the earlier atomically. The
# figures go first; a mixed pair is caught by the SHA-256 they hold.
rm -f "$figures"
[ -n "$no_figures" ] || mv -f "$figures_partial" "$figures"
mv -f "$partial" "$file"

# From here the dump is safe, and a problem with a receipt never costs it. What went wrong is said
# at the end, after everything else is done.
copied=""
if [ -z "$no_receipts" ]; then
  set -- backup --folder "$receipts"
  [ -n "$no_figures" ] || set -- "$@" --figures "$figures"
  if ! copied=$(python "$manage" receipt_files "$@"); then
    if [ -n "$no_figures" ]; then
      # The app itself does not run. As with the figures: said here, and the weekly check alarms.
      copied="receipts not copied"
    else
      no_receipts="receipt files are missing, damaged or not copied"
    fi
  fi
  exec 7>&-
fi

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
  sort -rz | tail -zn +"$((keep + 1))" | sed -z 's/^\(.*\)\.dump$/&\x00\1.json/' | xargs -0r rm -f --

# The rollback needs these only minutes after a deploy. Older ones would keep data longer than the
# privacy page says (ticket 084).
find "$dir" -maxdepth 1 -type f \( -name predeploy.dump -o -name predeploy.sha \) -mtime "+$((keep - 1))" -delete

# After the old dumps are gone: the copies none of the kept ones names. The names are printed.
pruned=""
if [ -z "$no_figures" ]; then
  pruned=$(python "$manage" receipt_files prune --backups "$dir" --folder "$receipts") ||
    no_receipts=${no_receipts:-old receipt files could not be removed}
fi

# copy_off <file or folder> <where> [flags for the comparison]: copy, then compare (ticket 079).
# Says what is wrong in $problem, in our words: rclone's own lines go to the log only, because they
# can name the account and the problem goes out with the ping.
copy_off() {
  from=$1
  to=$2
  shift 2
  problem="rclone copy to $to failed"
  # --checksum: without it a damaged file there with the right size and time would stay.
  rclone copy --checksum "$from" "$to" || return 1
  problem="the copy of $(basename "$from") at $to"
  # --one-way: there are always more days there than here.
  compared=$(rclone check --one-way --combined - "$@" "$from" "$to") && return 0
  case "$compared" in
    *'* '*) problem="$problem differs" ;;
    *'+ '*) problem="$problem is missing" ;;
    *) problem="$problem could not be read back" ;;
  esac
  return 1
}

if [ -n "${BACKUP_REMOTE:-}" ]; then
  # --download reads the copy back and compares every byte: a few MB, and true for every kind of
  # remote. The receipts are too many for that every night; their checksums are compared.
  copy_off "$file" "$BACKUP_REMOTE" --download || fail "$problem; local copy kept at $file"
  if [ -z "$no_figures" ]; then
    copy_off "$figures" "$BACKUP_REMOTE" --download || fail "$problem; local copy kept at $figures"
  fi
  if [ -d "$receipts" ]; then
    copy_off "$receipts" "$BACKUP_REMOTE/receipts" || no_receipts=${no_receipts:-$problem}
  fi
  # Written down until the remote has deleted them, or one failure would keep them there for ever
  # (ticket 084). By name, never "make it the same": an empty folder here must not empty the copy.
  to_erase="$dir/.receipts-to-erase"
  [ -z "$pruned" ] || printf '%s\n' "$pruned" >>"$to_erase"
  if [ -s "$to_erase" ]; then
    if rclone delete --files-from "$to_erase" "$BACKUP_REMOTE/receipts"; then
      rm -f "$to_erase"
    else
      echo "backup.sh: erased receipts are still at $BACKUP_REMOTE; tried again next time" >&2
    fi
  fi
fi
summary="backup: $file ($(wc -c <"$file") bytes)${BACKUP_REMOTE:+, copied and checked: $BACKUP_REMOTE}${copied:+, $copied}$no_figures"
echo "$summary"
if [ -n "$no_receipts" ]; then
  # Before a deploy only a warning: one lost photo must not stop every release.
  [ -z "$predeploy" ] || { echo "backup.sh: $no_receipts" >&2; exit 0; }
  fail "$no_receipts; the database backup is fine"
fi
