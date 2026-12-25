#!/usr/bin/env bash
# New server, after bootstrap.sh and with .env filled in. docs/move-server.md
#   move-in.sh --prepare              build the images while the old server still runs
#   move-in.sh <package> <sha256>     restore, check, migrate, start without the tunnel
#   move-in.sh --go-live              start the tunnel, once the old server is off
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"

say() { printf '== %s\n' "$*"; }
die() {
  echo "move-in.sh: $1" >&2
  exit 1
}

check_env() {
  [ -f .env ] || die "no .env in $SHARELO_DIR; copy it from the old server"
  [ -n "$(env_value SECRET_KEY)" ] || die "SECRET_KEY is empty in .env"
  [ -n "$(env_value TUNNEL_TOKEN)" ] || die "TUNNEL_TOKEN is empty in .env"
  case "$(env_value SHARELO_HOST)" in
    "" | *example.com) die "SHARELO_HOST is empty or the example in .env" ;;
  esac
}

prepare() {
  case "$(hold_state)" in
    "" | prepared) ;;
    *) die "a move is already under way here ($(hold_state))" ;;
  esac
  [ ! -f .release.env ] || die "the app was already started on this server"
  # From here the auto-deploy timer keeps off.
  set_hold prepared
  say "Building the images (the slow part; the old server still runs)"
  "${COMPOSE[@]}" build
  "${COMPOSE[@]}" pull db cloudflared
  say "Ready. Nothing is running here yet. Next: docs/move-server.md, step 5."
}

restore() {
  local package=$1 sum=$2 folder commit name tables dump format
  [ -f "$package" ] || die "$package does not exist"
  [ "$(sha256sum "$package" | cut -d' ' -f1)" = "$sum" ] ||
    die "the SHA-256 of $package is not the one given; copy it again"
  case "$(hold_state)" in
    "" | prepared) ;;
    *) die "a move is already under way here ($(hold_state))" ;;
  esac
  umask 077
  # Its own folder: nothing already in the backup folder is replaced.
  folder="$HOST_BACKUP_DIR/move-in"
  mkdir -p "$folder"
  tar -xf "$package" -C "$folder" --no-same-owner move.txt
  format=$(sed -n 's/^format=//p' "$folder/move.txt")
  # 1: from before the receipt photos (ticket 070), so there are none in it.
  case "$format" in 1 | 2) ;; *) die "the package has an unknown format" ;; esac
  commit=$(sed -n 's/^commit=\([0-9a-f]\{40\}\)$/\1/p' "$folder/move.txt")
  name=$(sed -n 's/^name=\(sharelo-[0-9-]\{10\}\)$/\1/p' "$folder/move.txt")
  if [ -z "$commit" ] || [ -z "$name" ]; then die "the package does not say what it holds"; fi
  tar -xf "$package" -C "$folder" --no-same-owner "$name.dump" "$name.json"
  mkdir -p "$folder/receipts"
  if tar -tf "$package" | grep '^receipts/' >"$folder/names"; then
    tar -xf "$package" -C "$folder" --no-same-owner --files-from "$folder/names"
  fi

  "${COMPOSE[@]}" up -d --wait db
  tables=$("${COMPOSE[@]}" exec -T db psql -U "$DB_USER" -d "$DB_NAME" --set=ON_ERROR_STOP=1 -tA \
    -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'") || die "the database does not answer"
  [ "$tables" = 0 ] || die "the database here already has $tables tables; docs/move-server.md says how to put it aside"
  set_hold prepared

  if [ "$(git rev-parse HEAD)" != "$commit" ]; then
    say "This checkout is not the old server's version: building ${commit:0:7}"
    git fetch -q origin
    git checkout -q --force -B "$(env_value DEPLOY_BRANCH main)" "$commit"
    "${COMPOSE[@]}" build
  fi

  say "Restoring"
  dump="$CONTAINER_BACKUP_DIR/move-in/$name.dump"
  "${COMPOSE[@]}" run --rm -T --no-deps cron /app/deploy/restore.sh "$dump"
  # Never replaces a file, so a second try after a stop half-way is fine.
  "${COMPOSE[@]}" run --rm -T --no-deps cron python manage.py receipt_files restore \
    --figures "${dump%.dump}.json" --folder "$CONTAINER_BACKUP_DIR/move-in/receipts" ||
    die "the receipt files are not complete; nothing was started. Copy the package again"
  say "Comparing with the figures of the old server"
  # Before migrate: from here on the copy must still be exactly what was packed.
  "${COMPOSE[@]}" run --rm -T --no-deps cron /app/deploy/verify-backup.sh --in-place "$dump" ||
    die "the restored copy is not what the old server had; nothing was started. Go back: move-out.sh --undo on the old server"

  say "Starting the app without the tunnel"
  "${COMPOSE[@]}" run --rm -T backend python manage.py migrate --noinput
  write_release
  "${COMPOSE[@]}" up -d backend
  "${COMPOSE[@]}" run --rm -T --no-deps cron curl -fsS -o /dev/null --max-time 10 --retry 20 \
    --retry-delay 5 --retry-all-errors --retry-max-time 120 "http://backend:8000/api/health?db=1" ||
    die "the app does not answer; see: docker compose logs backend"
  set_hold restored
  say "The data is here and the app answers. Next: move-in.sh --go-live"
}

go_live() {
  local host code
  [ "$(hold_state)" = "restored" ] || die "restore the package first: move-in.sh <package> <sha256>"
  host=$(env_value SHARELO_HOST)
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "https://$host/api/health") || code=000
  # 530 is Cloudflare saying no tunnel is connected. 502 is not enough: a connected tunnel whose
  # app is stopped answers that, and two connected tunnels would split people over two databases.
  case "$code" in
    530) ;;
    000) die "https://$host does not answer at all, so it is unknown whether the old server is off" ;;
    *) die "https://$host answered $code, not 530: a tunnel is still connected. Run move-out.sh on the old server, or stop its cloudflared" ;;
  esac
  rm -f "$HOLD_FILE"
  say "Starting everything, the tunnel included"
  "${COMPOSE[@]}" up -d
  curl -fsS -o /dev/null --max-time 10 --retry 20 --retry-delay 5 --retry-all-errors \
    --retry-max-time 120 "https://$host/api/health?db=1" ||
    die "started, but https://$host does not answer yet; see: docker compose logs cloudflared"
  say "Live: https://$host runs on this server"
}

main() {
  cd "$SHARELO_DIR"
  case "${1:-} $#" in
    "--prepare 1" | "--go-live 1") ;;
    -* | " 0") die "usage: move-in.sh --prepare | <package> <sha256> | --go-live" ;;
    *" 2") ;;
    *) die "usage: move-in.sh --prepare | <package> <sha256> | --go-live" ;;
  esac
  take_lock || die "a deploy is running; try again in a few minutes"
  check_env
  case "$1" in
    --prepare) prepare ;;
    --go-live) go_live ;;
    *) restore "$1" "$2" ;;
  esac
}

# On the last line, with exit: a checkout above replaces this file while bash reads it.
main "$@"; exit
