# ADR 026 — Figures beside every backup, and a hold file during a move

Status: accepted (ticket 068).

- **A backup is judged against figures taken with it, not against the live database.** `backup.sh` writes
  `sharelo-<day>.json` from the same database snapshot as the dump. Restored copy ≠ figures: the backup is wrong. Live ≠ restored
  copy: something changed since. Without the figures the two cannot be told apart, and a lost expense would pass as a new one.
- **`pg_restore --list` proves nothing about completeness.** The table of contents comes first, so half a file passes. Only a
  restore, the size and the SHA-256 count.
- **The figures never cost a backup.** If they fail, the dump is kept, or taken again without the app; the check then says so.
- **The temporary database is on the live server**, because there is only one. So: a reserved name ending (`_verify`) that is
  checked against the live name, and a free-space limit read by Postgres itself (2 × live size or 3 × dump, plus 1 GiB).
- **One place sends the alarm** (`watch_backups`, daily). It asks for the last result, so a check that never ran, or was killed, is
  noticed as well. A dead `cron` or server is healthchecks.io's part.
- **A hold file keeps two servers from running at once.** Every script that could start the app looks at it. Going live also needs
  Cloudflare's 530 ("no tunnel connected"). 502 is refused: a connected tunnel with a stopped app answers that.
- **Receipt files (070).** The figures list every file the database names, with size and SHA-256. The backup keeps one copy of each. It
  removes a copy only when no kept backup names it, and none at all if one of them has no figures.
- **A receipt problem never costs the dump.** At night the run then ends with an error, so healthchecks.io alarms. Before a deploy it only
  warns: one lost photo must not block every release.
- **A copy off the server counts only after it was compared (079).** `rclone copy` exits 0 and keeps a wrong file there when size and
  time are the same, so it runs with `--checksum`, and `rclone check` follows. The dump and its figures are read back in full
  (`--download`), because without that a remote that knows no checksums passes with nothing compared. The receipts are compared by checksum only:
  reading all of them back every night grows without end.
- **`watch_backups` also asks the remote (079).** The limit is the same 36 hours, on the age of the data, in the same single alarm. The first
  failed copy is healthchecks.io's part, as for the dump itself.
- **One rclone, for the server and the tests (079):** `deploy/install-rclone.sh` holds the version and its checksums. A stub had hidden all of this.
- The move package is `format=2` and holds exactly the named files. `format=1` is still read; there were no receipts then.
