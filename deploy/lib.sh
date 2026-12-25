# Shared by the host-side scripts (update.sh, autodeploy.sh). Sourced, never run.
# shellcheck shell=bash

# The checkout the server runs; tests point it at a throwaway clone.
SHARELO_DIR=${SHARELO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
export SHARELO_DIR

# shellcheck disable=SC2034  # read by the scripts that source this file
# The one compose invocation for the server; docs/deploy.md uses the same pair of files.
COMPOSE=(docker compose -f compose.prod.yml -f deploy/compose.server.yml)

# shellcheck disable=SC2034  # read by autodeploy.sh
# Literals in compose.prod.yml (POSTGRES_USER/POSTGRES_DB, DATABASE_URL), never from .env;
# test_rollback_db_names_match_compose keeps them equal.
DB_USER=sharelo
# shellcheck disable=SC2034
DB_NAME=sharelo
# shellcheck disable=SC2034  # read by autodeploy.sh
# The backup dir as the cron container sees it (bind-mounted from the host's same path).
CONTAINER_BACKUP_DIR=/var/backups/sharelo

# Process env first, then .env. .env is never sourced: values may hold spaces or quotes.
env_value() {
  local key=$1 default=${2:-} value=${!1:-}
  if [ -z "$value" ] && [ -f "$SHARELO_DIR/.env" ]; then
    value=$(grep -E "^${key}=" "$SHARELO_DIR/.env" | tail -n 1 | cut -d= -f2- || true)
    value=${value%\"}
    value=${value#\"}
  fi
  printf '%s' "${value:-$default}"
}

# "out", "prepared" or "restored" while a move to another server is under way (ticket 068,
# docs/move-server.md). While it is there nothing may start the app on this server.
HOLD_FILE=${STATE_DIR:-/var/lib/sharelo}/move-hold
HOST_BACKUP_DIR=${HOST_BACKUP_DIR:-/var/backups/sharelo}

hold_state() { cat "$HOLD_FILE" 2>/dev/null || true; }

set_hold() {
  mkdir -p "$(dirname "$HOLD_FILE")"
  printf '%s\n' "$1" >"$HOLD_FILE"
}

# refuse_while_held <script>: a deploy or restart would start the app on both servers.
refuse_while_held() {
  local state
  state=$(hold_state)
  [ -n "$state" ] || return 0
  if [ "$state" = "out" ]; then
    echo "$1: this server was moved out and is held; undo with deploy/move-out.sh --undo" >&2
  else
    echo "$1: a move to this server is not finished ($state); see docs/move-server.md" >&2
  fi
  exit 1
}

# Settings "Version"; read by the backend container (env_file).
write_release() {
  printf 'SHARELO_COMMIT=%s\nSHARELO_DEPLOYED_AT=%s\n' \
    "$(git rev-parse --short=7 HEAD)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >.release.env
}

# Same lock for the timer and a manual update.sh, so two deploys never overlap.
take_lock() {
  local state_dir=${STATE_DIR:-/var/lib/sharelo}
  mkdir -p "$state_dir"
  exec 9>"$state_dir/autodeploy.lock"
  flock -n 9
}
