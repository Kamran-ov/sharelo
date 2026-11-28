#!/usr/bin/env bash
# Pull-based auto-deploy, run every 10 minutes by the sharelo-autodeploy systemd timer on the
# host (not in the cron container: a deploy recreates that container). docs/adr/003-server-deploy.md
# Exit codes: 0 nothing to do or deployed; 1 refused or rolled back cleanly; 2 rollback FAILED.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"
cd "$SHARELO_DIR"

# No .env yet (bootstrap stopped for it) or switched off: not configured to deploy.
if [ ! -f .env ] || [ "$(env_value AUTODEPLOY 1)" = "0" ]; then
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

"${COMPOSE[@]}" exec -T cron /app/deploy/backup.sh || {
  rc=$?
  log "backup failed (exit $rc); deploy of ${new:0:7} skipped"
  exit 1
}

reason=""
"$here/update.sh" "$new" || reason="update failed (exit $?)"
if [ -z "$reason" ]; then
  # One bounded command: no new try starts after 50 s, the last one is capped at 10 s.
  curl -fsS -o /dev/null --max-time 10 --retry 10 --retry-delay 5 --retry-all-errors \
    --retry-max-time 50 "https://$host/api/me" || reason="health check failed (curl exit $?)"
fi
if [ -z "$reason" ]; then
  rm -f "$failed_file"
  log "deployed ${old:0:7}→${new:0:7}"
  exit 0
fi

printf '%s\n' "$new" >"$failed_file"
# The database is not restored: that would discard writes made since the backup.
if "$here/update.sh" "$old"; then
  log "rolled back ${new:0:7}→${old:0:7}: $reason"
  exit 1
else
  rc=$?
  log "rollback to ${old:0:7} FAILED (exit $rc) after $reason; site may be down"
  exit 2
fi
