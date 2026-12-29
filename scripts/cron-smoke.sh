#!/usr/bin/env bash
# Ticket 047: start the real cron image with the server's pair of compose files and prove it
# stays up and can back up. CI only (job `server`, `make cron-smoke`): it creates and
# bind-mounts the host's /var/backups/sharelo and /etc/sharelo exactly as deploy/bootstrap.sh
# does, which must never happen on a laptop or the server. See docs/testing.md.
set -euo pipefail

if [ "${CI:-}" != "true" ]; then
  echo "cron-smoke.sh: runs only in CI (CI=true); it writes /var/backups/sharelo on this host" >&2
  exit 2
fi

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
wait_seconds=${CRON_SMOKE_WAIT:-150}
export SECRET_KEY=ci-only-not-a-secret SHARELO_HOST=sharelo.example.test TUNNEL_TOKEN=ci-only
compose=(docker compose -p sharelo-cron-smoke -f compose.prod.yml -f deploy/compose.server.yml)

# Same owner (root, bootstrap runs under sudo) and mode as deploy/bootstrap.sh.
sudo install -d -o root -g root -m 700 /var/backups/sharelo /etc/sharelo

failed=0
fail() {
  echo "cron-smoke: FAIL: $1" >&2
  failed=1
}
cleanup() {
  rc=$?
  if [ "$rc" != 0 ] || [ "$failed" = 1 ]; then
    "${compose[@]}" ps -a || true
    "${compose[@]}" logs --no-color --tail 50 cron || true
  fi
  "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT

"${compose[@]}" build backend cron
# Not cloudflared: no tunnel in CI. The db is compose's own postgres:17 with a throwaway volume.
"${compose[@]}" up -d db backend cron
echo "cron-smoke: waiting ${wait_seconds}s for the cron container to settle"
sleep "$wait_seconds"

cid=$("${compose[@]}" ps -a -q cron)
[ -n "$cid" ] || fail "(a) no cron container exists"
state=$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$cid" 2>/dev/null || echo "unknown ?")
echo "cron-smoke: cron state/restarts = $state"
[ "$state" = "running 0" ] || fail "(a) cron must be 'running 0' (status restart-count), got '$state'"

logs=$("${compose[@]}" logs --no-color cron 2>&1 || true)
grep -q 'read crontab: /etc/crontab' <<<"$logs" || fail "(b) the cron scheduler never read /etc/crontab"
if grep -q 'level=fatal' <<<"$logs"; then fail "(b) cron logs contain level=fatal"; fi

if [ "$failed" = 0 ]; then
  if out=$("${compose[@]}" exec -T cron /app/deploy/backup.sh 2>&1); then
    echo "$out"
    day=$(date -u +%F)
    file="/var/backups/sharelo/sharelo-$day.dump"
    grep -q "^backup: $file (" <<<"$out" || fail "(c) backup.sh did not print $file"
    sudo test -s "$file" || fail "(c) $file is missing or empty on the host"
    "${compose[@]}" exec -T cron pg_restore --list "$file" >/dev/null ||
      fail "(c) pg_restore cannot read $file"
    # 079: the image's own rclone copies and compares, with a folder as the remote.
    offsite=$("${compose[@]}" exec -T -e BACKUP_REMOTE=/tmp/offsite cron /app/deploy/backup.sh 2>&1) ||
      fail "(e) backup.sh with a remote failed"
    echo "$offsite"
    grep -q ', copied and checked: /tmp/offsite' <<<"$offsite" || fail "(e) the copy was not checked"
    if grep -q 'ERROR' <<<"$offsite"; then fail "(e) rclone logged an ERROR"; fi
    pinned=$(sed -n 's/^version=//p' deploy/install-rclone.sh)
    "${compose[@]}" exec -T cron rclone version | grep -qx "rclone v$pinned" ||
      fail "(e) the image does not have rclone $pinned"
    # 068: that backup restores, with the image's own pg client against postgres:17.
    if check=$("${compose[@]}" exec -T cron /app/deploy/verify-backup.sh 2>&1); then
      echo "$check"
      grep -q '^OK: ' <<<"$check" || fail "(d) verify-backup.sh did not say OK"
      sudo grep -q '^OK: ' /var/log/sharelo/verify.log || fail "(d) nothing in verify.log on the host"
    else
      echo "$check" >&2
      fail "(d) verify-backup.sh failed inside the cron container"
    fi
  else
    echo "$out" >&2
    fail "(c) backup.sh failed inside the cron container"
  fi
fi

if [ "$failed" = 1 ]; then
  exit 1
fi
echo "cron-smoke: OK — cron running with 0 restarts after ${wait_seconds}s; backup written and readable"
