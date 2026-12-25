#!/usr/bin/env bash
# Open or close sign-up on the server: rewrites the one REGISTRATION_OPEN= line in .env and
# recreates the backend so it reads it. See docs/ops.md "Open or close registration".
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$here/lib.sh"
cd "$SHARELO_DIR"
refuse_while_held registration.sh

case "${1:-}" in
  open) value=true state=open ;;
  close) value=false state=closed ;;
  *)
    echo "usage: registration.sh open|close" >&2
    exit 2
    ;;
esac
if [ ! -f .env ]; then
  echo "registration.sh: no .env in $SHARELO_DIR" >&2
  exit 2
fi

# Fixed key, never `source .env`; every other line is kept as it is. mktemp makes the copy 0600.
tmp=$(mktemp .env.XXXXXX)
grep -v '^REGISTRATION_OPEN=' .env >"$tmp" || true
printf 'REGISTRATION_OPEN=%s\n' "$value" >>"$tmp"
mv -f "$tmp" .env

"${COMPOSE[@]}" up -d backend
echo "registration $state (REGISTRATION_OPEN=$value)"
