---
id: 079
title: Off-server backup copy — current rclone, and an alert when it fails
status: in-review
risk: normal
depends_on: [086]
pr: 134
---

## Goal
Copying to Cloudflare R2 works since 2026-12-28, but Debian's rclone 1.60.1 logs `501 NotImplemented` on the first
attempt of every file and only succeeds on the second. Errors that mean nothing hide the one that matters. And nobody
is told when the copy in R2 stops arriving.

## Scope
1. Install a current rclone release in the image that runs the backups, with a fixed version and a checksum, for amd64
   and arm64 (068). Remove Debian's package.
2. After a copy, the script checks that the files in the remote are the same as the local ones. The backup line says
   "copied and checked", or fails with the reason. A failed copy never removes or damages the local backup.
3. `watch_backups` (068) also looks at the remote when `BACKUP_REMOTE` is set: a newest dump there older than 36 hours,
   or an unreachable remote, sends the operator push. No `BACKUP_REMOTE`: no alert, but the health page says "only on
   this server".
4. `docs/deploy.md` step 7: account API token instead of user token, 90 days instead of 30 for the prefix `sharelo-`
   and why, `no_check_bucket = true`, `up -d --force-recreate cron` after changing `.env`, and the compare command
   with `--download`.
5. `docs/deploy.md`, email: the Brevo API key (`xkeysib-`, not the SMTP key), permission Transactional email only, and
   the monthly `send_test_email`, because unused keys expire after 90 days.

## Acceptance
- Remote copy missing or older than 36 hours -> one push; fresh -> none (pytest, KEY).
- A copy that differs from the original is reported as failed (test with a local folder as remote).
- The remote failing leaves the local backup and its 14-day rotation as before (test).
- The image builds for amd64 and arm64; a wrong checksum stops the build.
- Production check in `docs/ops.md`: run `backup.sh` against R2 -> no ERROR line.
