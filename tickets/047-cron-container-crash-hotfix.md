---
id: 047
title: Hotfix — cron container crash-loops on the server (supercronic fork exec), blocking backups and deploys
status: in-review
risk: risky
depends_on: [046]
pr: 65
---

## Goal
The `cron` service runs continuously on the server, so nightly backups, the daily job
(recurring expenses, exchange rates, notifications) and auto-deploy's pre-deploy backup work.
Today it restarts every minute and every auto-deploy is skipped with "backup failed".

## Evidence (server, Release 2, 2026-12-05)
- `docker compose … ps`: `sharelo-cron-1 … Restarting (1)`; all other services up.
- `logs cron`, repeating every ~60 s:
  `level=info msg="reaping dead processes"` then
  `level=fatal msg="Failed to fork exec: no such file or directory"`.
- Inside the image: `uname -m` = x86_64, `/usr/local/bin/supercronic` present, executable,
  `v0.2.33` (checksum-verified in `Dockerfile` lines 31–44); `sh` exists.
- `deploy.log`: `backup failed (exit 1); deploy of ae85b94 skipped` every 10 minutes, because
  `backup.sh` runs via `docker compose exec cron`, which fails while the container restarts.
- Likely cause: supercronic as PID 1 enables its zombie reaper, which re-executes itself via
  its start name (`supercronic`, not an absolute path) and fails. Verify before fixing.

## Scope
- Reproduce first: run the `cron` service from `compose.prod.yml` + `deploy/compose.server.yml`
  for at least 3 minutes in the builder session (Docker not available there? then document
  the reproduction run by Kamran on the server in the REPORT and reproduce with the image's
  entrypoint under `docker run` locally in CI/test if possible).
- Fix, keeping it minimal and robust:
  - start supercronic by its absolute path (`/usr/local/bin/supercronic …`) in the image CMD;
  - `init: true` on the `cron` service (Docker's init reaps zombies, supercronic is not PID 1);
  - if supercronic still enables reaping, pass its flag to disable it (check v0.2.33 options).
- Smoke test that cannot pass vacuously: a CI job (or `make` target run in CI on PRs touching
  `Dockerfile`, `compose*.yml`, `deploy/**`) builds the cron image, starts the cron service
  with the server compose files and a throwaway Postgres, waits 150 s, asserts the container
  is `running` with restart count 0, and runs `deploy/backup.sh` inside it successfully.
- `autodeploy.sh`: when the cron container is not running, log a specific line
  (`backup failed: cron container not running (status <X>)`) instead of the generic exit code.
- `docs/deploy.md` production checks: add "`cron` status is Up with restarts 0 after 5 min".

## Out of scope
- Replacing supercronic, changing schedules.

## Acceptance
- Smoke test red on the current `main` image (restarting / backup fails) and green after the
  fix (KEY pair; red output in the REPORT).
- After merge and release, on the server (Kamran runs, REPORT lists the commands):
  `ps` shows cron Up > 5 min with 0 restarts; `exec cron /app/deploy/backup.sh` prints the
  dump path; the next auto-deploy run logs `deployed …` or nothing to do, not `backup failed`.
