# ADR 004 — Auto-deploy rollback restores the database when the release migrated it

Date: 2026-11-28 · Ticket 025 · Supersedes ADR 003 point 4

## Context
ADR 003 rolled back only the code: the old commit restarted on whatever schema the failed release
left, on the grounds that migrations here are additive and a restore discards writes. Ticket 025
(Kamran) requires the opposite when the failed release applied migrations: the old code must not
run on a schema it was not written for.

## Decision
1. `autodeploy.sh` compares the `django_migrations` rows, read through the `db` container, before
   the update and after the failure. Different, or unreadable either time → the release migrated.
   (Not `manage.py showmigrations`: after a failed release the backend image may be the broken
   part; the `db` container is untouched by a deploy.)
2. The pre-deploy backup is written as `predeploy.dump` plus `predeploy.sha` (the release being
   deployed), the old pair deleted before `pg_dump`, the marker written last. A restore happens
   only when the marker equals the release; otherwise no restore, exit 2, alert.
3. Restore order: stop `backend` and `cron`, rename the live database to
   `sharelo_failed_<sha7>_<UTC time>`, create an empty `sharelo`, `restore.sh predeploy.dump`, then
   `update.sh <old>`. A failed restore puts the renamed database back. Nothing is dropped
   automatically.
4. Exit 1 = rolled back (with or without restore, as needed); exit 2 = a needed restore did not
   happen, or the code rollback failed. Both ping healthchecks `/fail`.

## Consequences
- Writes between the pre-deploy backup and the rollback (build + migrate + ≤60 s health check;
  minutes) exist only in `sharelo_failed_*`; `docs/ops.md` shows how to inspect and drop it.
- Each rollback with a restore leaves one renamed database until Kamran drops it.
- The marker read and the restore use `docker compose run cron`, i.e. the cron image as last
  built (the failed release's, when it built). A `run` that fails for any reason reads as "marker
  missing" → no restore, exit 2, never a silent success.
