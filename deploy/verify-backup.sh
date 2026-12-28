#!/bin/sh
# Prove that a backup restores (ticket 068). Runs in the cron container, weekly from the crontab.
#   verify-backup.sh [file.dump]             restore into a temporary database and compare; the
#                                            newest backup when no file is given
#   verify-backup.sh --exact [file.dump]     same, and the live database must equal the backup
#                                            (deploy/move-out.sh, writes stopped)
#   verify-backup.sh --in-place file.dump    DATABASE_URL already is the restored copy: compare
#                                            only (deploy/move-in.sh)
# Exit 0 OK, 1 failed, 2 refused. The last line says which. See docs/deploy.md "Restore".
set -eu
here=$(cd "$(dirname "$0")" && pwd)
manage="$here/../manage.py" # /app in the image; backend/ in the repository
[ -f "$manage" ] || manage="$here/../backend/manage.py"

dir=${BACKUP_DIR:-/var/backups/sharelo}
log=${VERIFY_LOG:-/var/log/sharelo/verify.log}
mode=weekly
case "${1:-}" in
  --exact) mode=exact && shift ;;
  --in-place) mode=in-place && shift ;;
  -*)
    echo "usage: verify-backup.sh [--exact | --in-place] [file.dump]" >&2
    exit 2
    ;;
esac
file=${1:-}

refuse() {
  echo "REFUSED: $1" >&2
  exit 2
}
if [ -z "${DATABASE_URL:-}" ]; then
  refuse "DATABASE_URL is missing or empty"
fi
umask 077
work=$(mktemp -d)
report="$work/report"
: >"$report"
created=""
recorded=""
reason=""

ask() { psql "$DATABASE_URL" --set=ON_ERROR_STOP=1 -qtA "$@"; }

# Only the weekly mode writes to the live database; in a move it must stay as it is.
record() {
  [ "$mode" = weekly ] || return 0
  python "$manage" record_job verify_backup "$1" "$2" ||
    echo "verify-backup.sh: the result could not be stored" >&2
}

on_exit() {
  rc=$?
  trap - EXIT
  if [ -n "$created" ]; then
    ask -c "DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)" ||
      echo "verify-backup.sh: could not remove the database $target" >>"$report"
  fi
  if [ "$rc" != 2 ]; then
    if [ "$rc" != 0 ]; then
      reason=${reason:-stopped with exit $rc}
      echo "FAILED: $reason" >>"$report"
    fi
    cat "$report"
    if [ -d "$(dirname "$log")" ]; then
      { date -u +%Y-%m-%dT%H:%M:%SZ && cat "$report"; } >>"$log" || true
    fi
    if [ -n "$recorded" ]; then
      if [ "$rc" = 0 ]; then record ok "$(tail -n 1 "$report")"; else record failed "$reason"; fi
    fi
  fi
  rm -rf "$work"
  exit "$rc"
}
trap on_exit EXIT

fail() {
  reason=$1
  exit 1
}

# Runs compare_figures; its last line is the verdict and becomes ours.
compare() {
  rc=0
  python "$manage" compare_figures --taken "${file%.dump}.json" "$@" >"$work/compared" || rc=$?
  verdict=$(tail -n 1 "$work/compared")
  if [ "$rc" = 0 ]; then
    cat "$work/compared" >>"$report"
    return 0
  fi
  case "$verdict" in
    "FAILED: "*)
      sed '$d' "$work/compared" >>"$report"
      fail "${verdict#FAILED: }"
      ;;
  esac
  cat "$work/compared" >>"$report"
  fail "the comparison did not run"
}

if [ "$mode" != in-place ]; then
  live=$(ask -c "SELECT current_database()") || fail "the live database does not answer"
  target=${VERIFY_DB:-${live}_verify}
  # The one name CREATE and DROP DATABASE ever get. Plain letters only, so it needs no quoting
  # rules; at most 63, because Postgres cuts longer names and could end up at another database.
  if [ "$target" = "$live" ]; then
    refuse "the target is the live database"
  fi
  if [ "${#target}" -gt 63 ] || [ "$(printf '%s' "$target" | wc -l)" != 0 ] ||
    ! printf '%s' "$target" | LC_ALL=C grep -Eqx '[a-z0-9_]+_verify'; then
    refuse "the target must be lower-case letters, digits and _, end in _verify and have at most 63 characters"
  fi
  readonly target
  exec 8>"$dir/.verify.lock" || refuse "cannot write in $dir"
  flock -n 8 || refuse "another check is running"
fi
if [ "$mode" = weekly ]; then
  # First, so a run that is killed counts as failed.
  recorded=1
  record failed "started, not finished"
fi

if [ -z "$file" ]; then
  # Name order is age order (YYYY-MM-DD).
  file=$(find "$dir" -maxdepth 1 -type f -name 'sharelo-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].dump' | sort | tail -n 1)
  [ -n "$file" ] || fail "there is no backup"
fi
[ -f "$file" ] || fail "$(basename "$file") does not exist"
[ -f "${file%.dump}.json" ] || fail "$(basename "$file") has no figures file next to it; take a new backup"
compare --dump "$file"

if [ -z "${RECEIPTS_DIR:-}" ]; then
  fail "RECEIPTS_DIR is missing or empty"
fi
if [ "$mode" = in-place ]; then
  python "$manage" db_figures --out "$work/restored.json" || fail "the restored copy cannot be read"
  compare --restored "$work/restored.json" --live-receipts "$RECEIPTS_DIR"
  exit 0
fi

rights=$(ask -c "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
[ "$rights" = t ] || fail "the database role is not a superuser, so it cannot create the temporary database"
# A killed run's leftover: the ending is reserved to this script, and the lock says none is running.
ask -c "DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)" 2>/dev/null ||
  fail "a leftover temporary database could not be removed"

# The copy lands on the live database's disk, and a full disk stops the app. Postgres looks at its
# own data directory, which is the server process's current directory; this container cannot.
free=$(ask -c "CREATE TEMP TABLE free_space (line text)" \
  -c "COPY free_space FROM PROGRAM 'df -B1 --output=avail .'" \
  -c "SELECT trim(line) FROM free_space WHERE line ~ '^ *[0-9]+ *\$'") || free=""
size=$(ask -c "SELECT pg_database_size(current_database())")
case "$free" in
  "" | *[!0-9]*) fail "the free disk space could not be read" ;;
esac
# A restore writes the data and about as much write-ahead log; a dump is compressed.
need=$((size * 2))
by_dump=$(($(wc -c <"$file") * 3))
[ "$need" -ge "$by_dump" ] || need=$by_dump
need=$((need + 1073741824))
if [ "$free" -lt "$need" ]; then
  fail "not enough disk space: $free bytes free, $need bytes needed"
fi

created=1
ask -c "CREATE DATABASE \"$target\""
# The same server and role, another database: only the name in the URL changes.
base=${DATABASE_URL%%\?*}
query=${DATABASE_URL#"$base"}
copy_url="${base%/*}/$target$query"
if ! DATABASE_URL="$copy_url" "$here/restore.sh" "$file" >"$work/restore" 2>&1; then
  cat "$work/restore" >>"$report"
  fail "the backup does not restore"
fi
DATABASE_URL="$copy_url" python "$manage" db_figures --out "$work/restored.json" ||
  fail "the restored copy cannot be read"
# The daily job erases receipt files only with this lock; without it one could go between the
# figures and the look at the folder.
mkdir -p "$RECEIPTS_DIR"
exec 7>"$RECEIPTS_DIR/.lock"
flock -w 600 7 || fail "the receipts are in use by another job"
python "$manage" db_figures --out "$work/live.json" || fail "the live database cannot be read"
set -- --restored "$work/restored.json" --live "$work/live.json"
set -- "$@" --backup-receipts "$dir/receipts" --live-receipts "$RECEIPTS_DIR"
[ "$mode" != exact ] || set -- "$@" --exact
compare "$@"
