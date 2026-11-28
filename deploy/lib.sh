# Shared by the host-side scripts (update.sh, autodeploy.sh). Sourced, never run.
# shellcheck shell=bash

# The checkout the server runs; tests point it at a throwaway clone.
SHARELO_DIR=${SHARELO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
export SHARELO_DIR

# shellcheck disable=SC2034  # read by the scripts that source this file
# The one compose invocation for the server; docs/deploy.md uses the same pair of files.
COMPOSE=(docker compose -f compose.prod.yml -f deploy/compose.server.yml)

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

# Same lock for the timer and a manual update.sh, so two deploys never overlap.
take_lock() {
  local state_dir=${STATE_DIR:-/var/lib/sharelo}
  mkdir -p "$state_dir"
  exec 9>"$state_dir/autodeploy.lock"
  flock -n 9
}
