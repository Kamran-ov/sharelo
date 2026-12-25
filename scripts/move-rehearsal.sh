#!/usr/bin/env bash
# Ticket 068: the whole move with real containers and the server's pair of compose files.
#   move-rehearsal.sh out <folder>   old server: start, fill, move-out.sh, package into <folder>
#   move-rehearsal.sh in <folder>    new server: move-in.sh with that package, then sign in
# CI only, each half on its own machine: it writes /var/backups/sharelo and /var/lib/sharelo on
# this host. No tunnel in CI, so `move-in.sh --go-live` is not part of it. See docs/testing.md.
set -euo pipefail

if [ "${CI:-}" != "true" ]; then
  echo "move-rehearsal.sh: runs only in CI (CI=true); it writes /var/backups/sharelo on this host" >&2
  exit 2
fi
half=${1:?out or in}
folder=${2:?folder of the package}
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
compose=(sudo --preserve-env=DOCKER_DEFAULT_PLATFORM docker compose -f compose.prod.yml -f deploy/compose.server.yml)

on_exit() {
  rc=$?
  if [ "$rc" != 0 ]; then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 60 || true
  fi
}
trap on_exit EXIT

echo "move-rehearsal: $half on $(uname -m), images ${DOCKER_DEFAULT_PLATFORM:-native}"
sudo install -d -o root -g root -m 700 /var/backups/sharelo /etc/sharelo
sudo install -d /var/log/sharelo /var/lib/sharelo
# The same values on both machines, as the guide has it: .env is copied by hand.
printf 'SECRET_KEY=ci-only-not-a-secret\nSHARELO_HOST=sharelo.example.test\nTUNNEL_TOKEN=ci-only\n' >.env

app() { "${compose[@]}" exec -T backend python - "$@" <scripts/move_rehearsal_app.py; }

case "$half" in
  out)
    "${compose[@]}" build backend cron
    "${compose[@]}" up -d --wait db
    "${compose[@]}" run --rm -T backend python manage.py migrate --noinput
    "${compose[@]}" up -d backend cron
    app fill
    app show | tee "$folder/before.txt"
    started=$(date +%s)
    sudo deploy/move-out.sh | tee "$folder/move-out.txt"
    echo "move-rehearsal: move-out took $(($(date +%s) - started)) s"
    running=$("${compose[@]}" ps --status running --services)
    [ "$running" = db ] || { echo "still running after move-out: $running" >&2; exit 1; }
    package=$(sed -n 's/^package: //p' "$folder/move-out.txt")
    sed -n 's/^sha256: //p' "$folder/move-out.txt" >"$folder/sha256.txt"
    sudo cat "$package" | tee "$folder/move.tar" >/dev/null
    ;;
  in)
    sudo --preserve-env=DOCKER_DEFAULT_PLATFORM deploy/move-in.sh --prepare
    started=$(date +%s)
    sudo --preserve-env=DOCKER_DEFAULT_PLATFORM deploy/move-in.sh "$folder/move.tar" "$(cat "$folder/sha256.txt")" |
      tee "$folder/move-in.txt"
    echo "move-rehearsal: move-in took $(($(date +%s) - started)) s"
    grep -q '^OK: ' "$folder/move-in.txt"
    "${compose[@]}" exec -T backend python -c 'import platform; print("backend runs on", platform.machine())'
    # `show` signs in through the API with the password chosen on the old machine.
    app show | tee "$folder/after.txt"
    diff "$folder/before.txt" "$folder/after.txt"
    running=$("${compose[@]}" ps --status running --services | sort | paste -sd,)
    [ "$running" = backend,db ] || { echo "expected backend and db only, got $running" >&2; exit 1; }
    ;;
  *)
    echo "usage: move-rehearsal.sh out|in <folder>" >&2
    exit 2
    ;;
esac
echo "move-rehearsal: $half OK"
