#!/bin/sh
# Restore a backup.sh dump into a FRESH database (DATABASE_URL). Refuses a database that
# already has tables, so it can never overwrite live data. See docs/deploy.md "Restore".
set -eu

file=${1:-}
if [ -z "$file" ]; then
  echo "usage: restore.sh <file.dump>   (DATABASE_URL = the empty target database)" >&2
  exit 2
fi
if [ -z "${DATABASE_URL:-}" ]; then
  echo "restore.sh: DATABASE_URL is missing or empty" >&2
  exit 2
fi
if [ ! -s "$file" ]; then
  echo "restore.sh: $file is missing or empty" >&2
  exit 3
fi
if ! pg_restore --list "$file" >/dev/null 2>&1; then
  echo "restore.sh: $file is not a readable pg_dump archive" >&2
  exit 3
fi
tables=$(psql "$DATABASE_URL" -tAc "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
if [ "$tables" != "0" ]; then
  echo "restore.sh: the target database already has $tables tables; restore only into a fresh database" >&2
  exit 3
fi

pg_restore --no-owner --exit-on-error --single-transaction --dbname "$DATABASE_URL" "$file"
echo "restored $file: $(psql "$DATABASE_URL" -tAc 'SELECT count(*) FROM ledger_expense') expenses"
