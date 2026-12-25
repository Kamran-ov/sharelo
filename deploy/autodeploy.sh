#!/usr/bin/env bash
# Pull-based auto-deploy, run every 10 minutes by the sharelo-autodeploy systemd timer on the
# host (not in the cron container: a deploy recreates that container). docs/adr/003-server-deploy.md
# A release that applied migrations is rolled back WITH its pre-deploy dump, the live database
# renamed aside first (docs/adr/004-rollback-restores-db.md).
# Exit codes: 0 nothing to do or deployed; 1 refused or rolled back cleanly; 2 rollback FAILED
# or a needed database restore did not happen.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"
# shellcheck source-path=SCRIPTDIR source=hc.sh
. "$here/hc.sh"
cd "$SHARELO_DIR"

# No .env yet (bootstrap stopped for it) or switched off: not configured to deploy.
if [ ! -f .env ] || [ "$(env_value AUTODEPLOY 1)" = "0" ]; then
  exit 0
fi
# A move to another server is under way: a deploy would start the app here again (ticket 068).
if [ -n "$(hold_state)" ]; then
  exit 0
fi
state_dir=${STATE_DIR:-/var/lib/sharelo}
log_file=${LOG_FILE:-/var/log/sharelo/deploy.log}
mkdir -p "$state_dir" "$(dirname "$log_file")"
log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" | tee -a "$log_file"; }

if ! take_lock; then
  log "skipped: another run holds the lock"
  exit 0
fi
export SHARELO_LOCK_HELD=1

branch=$(env_value DEPLOY_BRANCH main)
host=$(env_value SHARELO_HOST)
hc_url=$(env_value HC_DEPLOY_URL)
if [ -z "$host" ]; then
  log "refused: SHARELO_HOST is missing in .env"
  exit 1
fi

out=$(git fetch -q origin "$branch" 2>&1) || {
  rc=$?
  log "fetch failed (exit $rc): ${out//$'\n'/ }"
  exit 1
}
new=$(git rev-parse "origin/$branch")
old=$(git rev-parse HEAD)
if [ "$new" = "$old" ]; then
  exit 0
fi
failed_file="$state_dir/failed-commit"
# A commit that already failed is not retried every 10 minutes; the next push to the branch is.
if [ -f "$failed_file" ] && [ "$(cat "$failed_file")" = "$new" ]; then
  exit 0
fi

# From here on a deploy runs: healthchecks hears its start and its outcome.
hc_ping "$hc_url" /start "deploying ${new:0:7}"
fail() {
  log "$1"
  hc_ping "$hc_url" /fail "$1"
  exit "$2"
}

rc=0
"${COMPOSE[@]}" exec -T -e BACKUP_PREDEPLOY="$new" cron /app/deploy/backup.sh || rc=$?
if [ "$rc" != 0 ]; then
  # A crash-looping cron container (047) fails every exec: say so instead of a bare exit code.
  cron_state=$("${COMPOSE[@]}" ps -a --format '{{.State}}' cron 2>/dev/null) || cron_state=unknown
  cron_state=$(printf '%s' "$cron_state" | head -n 1)
  if [ "$cron_state" != "running" ]; then
    fail "backup failed: cron container not running (status ${cron_state:-missing}); deploy of ${new:0:7} skipped" 1
  fi
  fail "backup failed (exit $rc); deploy of ${new:0:7} skipped" 1
fi

# Read from the db container, not `manage.py showmigrations`: after a failed release the backend
# image may be the broken part, the db container is untouched by a deploy.
applied_migrations() {
  "${COMPOSE[@]}" exec -T db psql -U "$DB_USER" -d "$DB_NAME" --set=ON_ERROR_STOP=1 -tA \
    -c "SELECT app || '.' || name FROM django_migrations ORDER BY 1"
}
before_ok=1
before=$(applied_migrations 2>/dev/null) || before_ok=0

reason=""
"$here/update.sh" "$new" || reason="update failed (exit $?)"
if [ -z "$reason" ]; then
  # One bounded command: no new try starts after 50 s, the last one is capped at 10 s.
  # ?db=1 queries Postgres (503 if it cannot): a release that boots without its database
  # fails here and rolls back (ADR 004, ticket 044).
  curl -fsS -o /dev/null --max-time 10 --retry 10 --retry-delay 5 --retry-all-errors \
    --retry-max-time 50 "https://$host/api/health?db=1" \
    || reason="health check failed (curl exit $?)"
fi
if [ -z "$reason" ]; then
  rm -f "$failed_file"
  log "deployed ${old:0:7}→${new:0:7}"
  hc_ping "$hc_url" "" "deployed ${old:0:7}→${new:0:7}"
  exit 0
fi

printf '%s\n' "$new" >"$failed_file"

# Did the failed release change the schema? Unknown counts as yes.
migrated=1
after_ok=1
after=$(applied_migrations 2>/dev/null) || after_ok=0
if [ "$before_ok" = 0 ] || [ "$after_ok" = 0 ]; then
  log "migration state unknown after ${new:0:7} failed; treating it as applied"
elif [ "$before" = "$after" ]; then
  migrated=0
  log "no migrations applied by ${new:0:7}"
else
  added=$(comm -13 <(printf '%s\n' "$before" | sort) <(printf '%s\n' "$after" | sort) | paste -sd, -)
  log "migrations applied by ${new:0:7}: ${added:-(changed)}"
fi

psql_admin() {
  "${COMPOSE[@]}" exec -T db psql -U "$DB_USER" -d postgres --set=ON_ERROR_STOP=1 -c "$1"
}

# Sets restore_state to "restored" or to why not; the live database is renamed, never dropped.
restore_state=""
restore_predeploy() {
  local dump="$CONTAINER_BACKUP_DIR/predeploy.dump" marker aside
  # `run` uses the cron image as last built (the failed release's when it built); a run that
  # fails for any reason leaves the marker empty, which refuses the restore.
  marker=$("${COMPOSE[@]}" run --rm --no-deps cron cat "$CONTAINER_BACKUP_DIR/predeploy.sha" 2>/dev/null) || marker=""
  marker=$(printf '%s' "$marker" | tr -d '[:space:]')
  if [ "$marker" != "$new" ]; then
    restore_state="restore skipped: predeploy dump not from this deploy (marker ${marker:-missing})"
    return 0
  fi
  if ! "${COMPOSE[@]}" run --rm --no-deps cron pg_restore --list "$dump" >/dev/null 2>&1; then
    restore_state="restore skipped: predeploy dump is not a readable archive"
    return 0
  fi
  aside="${DB_NAME}_failed_${new:0:7}_$(date -u +%Y%m%d%H%M)"
  log "restoring predeploy dump before rollback (live db kept as $aside)"
  if ! "${COMPOSE[@]}" stop backend cron; then
    restore_state="restore FAILED: could not stop backend and cron"
    return 0
  fi
  if ! psql_admin "ALTER DATABASE \"$DB_NAME\" RENAME TO \"$aside\""; then
    restore_state="restore FAILED: could not rename the live database"
    return 0
  fi
  if ! psql_admin "CREATE DATABASE \"$DB_NAME\" OWNER \"$DB_USER\""; then
    psql_admin "ALTER DATABASE \"$aside\" RENAME TO \"$DB_NAME\"" || true
    restore_state="restore FAILED: could not create an empty database"
    return 0
  fi
  if ! "${COMPOSE[@]}" run --rm --no-deps cron /app/deploy/restore.sh "$dump"; then
    psql_admin "DROP DATABASE \"$DB_NAME\"" || true
    psql_admin "ALTER DATABASE \"$aside\" RENAME TO \"$DB_NAME\"" || true
    restore_state="restore FAILED: restore.sh failed; live database put back"
    return 0
  fi
  restore_state="restored"
  log "restored predeploy dump"
}
if [ "$migrated" = 1 ]; then
  restore_predeploy
  [ "$restore_state" = "restored" ] || log "$restore_state"
fi

if "$here/update.sh" "$old"; then
  rc=0
else
  rc=$?
fi
if [ "$rc" != 0 ]; then
  fail "rollback to ${old:0:7} FAILED (exit $rc) after $reason; site may be down${restore_state:+; $restore_state}" 2
fi
if [ "$migrated" = 1 ] && [ "$restore_state" != "restored" ]; then
  fail "rolled back ${new:0:7}→${old:0:7}: $reason; $restore_state; old code runs on the new schema" 2
fi
fail "rolled back ${new:0:7}→${old:0:7}: $reason" 1
