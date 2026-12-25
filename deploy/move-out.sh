#!/usr/bin/env bash
# Old server: stop the app, take the last backup, prove it, and pack it. docs/move-server.md
#   move-out.sh          the server stays stopped and held afterwards; its data stays
#   move-out.sh --undo   start the app here again (the way back)
# If a step fails, the app is started again by itself.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"

say() { printf '== %s\n' "$*"; }
die() {
  echo "move-out.sh: $1" >&2
  exit 1
}

stopped=""
work=""
on_exit() {
  local rc=$?
  trap - EXIT
  [ -z "$work" ] || rm -rf "$work"
  if [ "$rc" != 0 ] && [ -n "$stopped" ]; then
    echo "move-out.sh: failed; starting the app on this server again" >&2
    rm -f "$HOLD_FILE" "$package.partial"
    "${COMPOSE[@]}" up -d || echo "move-out.sh: could not start it; run deploy/update.sh" >&2
  fi
  exit "$rc"
}

undo() {
  [ "$(hold_state)" = "out" ] || die "this server is not moved out; nothing to undo"
  rm -f "$HOLD_FILE"
  "${COMPOSE[@]}" up -d
  say "The app runs on this server again. Make sure the new server is off."
}

main() {
  cd "$SHARELO_DIR"
  case "${1:-}" in "" | --undo) ;; *) die "usage: move-out.sh [--undo]" ;; esac
  take_lock || die "a deploy is running; try again in a few minutes"
  if [ "${1:-}" = "--undo" ]; then
    undo
    return 0
  fi
  [ -z "$(hold_state)" ] || die "a move is already under way here ($(hold_state)); see docs/move-server.md"
  [ -f .env ] || die "no .env in $SHARELO_DIR"

  local running newest free need output dump name commit
  running=$("${COMPOSE[@]}" ps --status running --services)
  grep -qx db <<<"$running" || die "the db container is not running"
  grep -qx cron <<<"$running" || die "the cron container is not running"
  # Room on this disk: the last dump three times over (dump, package, reserve) and 1 GiB.
  newest=$(find "$HOST_BACKUP_DIR" -maxdepth 1 -name 'sharelo-*.dump' -printf '%f\t%s\n' | sort | tail -n 1 | cut -f2)
  free=$(df -B1 --output=avail "$HOST_BACKUP_DIR" | tail -n 1 | tr -d ' ')
  need=$((${newest:-0} * 3 + 1073741824))
  [ "$free" -ge "$need" ] || die "not enough disk space: $free bytes free, $need bytes needed"
  commit=$(git rev-parse HEAD)
  package="$HOST_BACKUP_DIR/sharelo-move-$(date -u +%Y%m%dT%H%M%SZ).tar"

  umask 077
  trap on_exit EXIT
  say "Stopping the app: from now on it is down"
  set_hold out
  stopped=1
  # cron too: the daily job could add an expense after the last backup.
  "${COMPOSE[@]}" stop cloudflared backend cron

  say "Last backup"
  output=$("${COMPOSE[@]}" run --rm -T --no-deps cron /app/deploy/backup.sh)
  echo "$output"
  dump=$(sed -n 's|^backup: \(/[^ ]*\.dump\) (.*|\1|p' <<<"$output" | tail -n 1)
  [ -n "$dump" ] || die "backup.sh did not name its file"
  name=$(basename "$dump" .dump)

  say "Restoring it into a temporary database and comparing"
  "${COMPOSE[@]}" run --rm -T --no-deps cron /app/deploy/verify-backup.sh --exact "$dump"

  say "Packing"
  work=$(mktemp -d)
  printf 'format=1\ncommit=%s\nname=%s\n' "$commit" "$name" >"$work/move.txt"
  # Exactly these three files. Never a folder: .env, rclone.conf and the tunnel token stay out.
  tar -cf "$package.partial" -C "$HOST_BACKUP_DIR" "$name.dump" "$name.json" -C "$work" move.txt
  mv -f "$package.partial" "$package"

  say "Done. This server stays stopped; its data stays where it is."
  echo "package: $package"
  echo "sha256: $(sha256sum "$package" | cut -d' ' -f1)"
  echo "Next: docs/move-server.md, step 6. The way back: deploy/move-out.sh --undo"
}

package=""
main "$@"
