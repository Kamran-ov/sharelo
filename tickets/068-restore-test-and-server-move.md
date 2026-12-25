---
id: 068
title: Prove the backup restores, and move to another server with one guide
status: in-review
risk: normal
depends_on: [067]
pr: 106
---

## Goal
Years of data live on one server that has to be replaced in spring 2027 (the AWS free plan ends). A backup nobody
has restored is not proven, and a move under time pressure is where data gets lost. Prove both now.

## Scope
1. **Restore check**: `deploy/verify-backup.sh` restores the newest backup into a temporary database, never the live
   one, and compares with the live database: rows per table, sum of expenses per group and currency, and balances per
   member. Prints OK or the differences, then removes the temporary database. Changes made since the backup was
   taken are reported as such, not as an error.
2. **Weekly run** of that check by cron. The result goes to a log and to the health page of the operator. A failed or
   missing check, or a newest backup older than 36 hours, sends the operator a push notification (033).
3. **Move**: `deploy/move-out.sh` (old server: stop writes, last backup, package what is needed) and
   `deploy/move-in.sh` (new server: restore, run the check, start). Target: Ubuntu on x86 and on ARM (Oracle free
   servers are ARM), so images must build on both.
4. Secrets (`.env`, tunnel token) are never put in the package. The guide lists what to copy by hand and how.
5. `docs/move-server.md`: numbered steps, expected output per step, how long the app is down, and how to go back.
   The Cloudflare tunnel must not run on both servers at once; the guide says when to switch.

## Rules
- Build and test in local containers only. Do not touch the live server.

## Acceptance
- Full rehearsal locally: old set of containers -> package -> fresh set -> check says OK, sign-in works (REPORT).
- KEY: remove one expense from the restored copy -> the check reports it. Shown red once.
- The check refuses to run when the target is the live database (test).
- A cut-off backup file is reported as failed, never as OK (test).
- Images build for amd64 and arm64.
