#!/usr/bin/env bash
# Deploy DEPLOY_BRANCH (default main), or the commit given as $1 (rollback), on the server.
# Never removes containers' volumes. See docs/deploy.md "Update by hand".
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"
cd "$SHARELO_DIR"

# autodeploy.sh already holds the lock and says so; anyone else must take it.
if [ "${SHARELO_LOCK_HELD:-}" != "1" ] && ! take_lock; then
  echo "update.sh: another deploy is running; try again in a few minutes" >&2
  exit 1
fi

branch=$(env_value DEPLOY_BRANCH main)
git fetch -q origin "$branch"
# The server never has local commits: this is `git pull` that also accepts a rollback target.
git checkout -q --force -B "$branch" "${1:-origin/$branch}"

"${COMPOSE[@]}" build
# A failing migration stops here, before any running container is replaced.
"${COMPOSE[@]}" run --rm backend python manage.py migrate --noinput
printf 'SHARELO_COMMIT=%s\nSHARELO_DEPLOYED_AT=%s\n' \
  "$(git rev-parse --short=7 HEAD)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >.release.env
"${COMPOSE[@]}" up -d
echo "deployed $(git log -1 --format='%h (%s)')"
