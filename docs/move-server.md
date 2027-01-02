# Move Sharelo to another server

For replacing the server, for example when a free plan ends. It works between x86 and Arm. The old server keeps all its data
until you delete it, so you can go back at every step.

**How long is the app down?** From step 4 to step 8. In the rehearsal (ticket 068: 588 expenses, a 0.2 MB
backup, x86 to Arm) the scripts took 13 seconds on the old server and 16 on the new one. Your servers are slower and have more data;
add the copying and the typing. Plan 15 minutes. The slow part, building the images, is done in step 3 while the old server still runs.

**The one rule:** the Cloudflare tunnel must never run on both servers. Cloudflare would send some people to one database and
some to the other. The scripts enforce it: `move-out.sh` stops the old tunnel, and `move-in.sh --go-live` refuses until
Cloudflare says that no tunnel is connected. Never start `cloudflared` by hand during a move.

`OLD` and `NEW` stand for how you reach the servers, for example `ubuntu@203.0.113.7`. "Laptop" is a terminal on your own
computer. On both servers:

```sh
cd /opt/sharelo
COMPOSE="docker compose -f compose.prod.yml -f deploy/compose.server.yml"
```

## What is not in the package

The package holds the database backup, its figures, the receipt photos and PDFs, and the version number. It never holds a secret. These you copy by hand,
in step 2:

| What | If it is lost or different on the new server |
|---|---|
| `SECRET_KEY` | everybody is signed out, and links in emails already sent stop working |
| `TUNNEL_TOKEN` | the tunnel does not start; the token is in Cloudflare → Zero Trust → Networks → Tunnels |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | no phone gets notifications until each person turns them on again |
| `BREVO_API_KEY`, `EMAIL_FROM` | no emails; a new key can be made at Brevo |
| `OPERATOR_NAME`, `OPERATOR_CONTACT`, `HOSTING` | the privacy page says they are missing. **Change `HOSTING`** when the new server is at another company or place |
| `OPERATOR_ADDRESS`, `OPERATOR_REGISTER` | nothing, if they were empty; else the privacy page and the terms lose these lines, and nothing reports it |
| `LIMIT_GROUPS`, `LIMIT_GROUP_MEMBERS`, `LIMIT_EXPENSES_PER_DAY`, `LIMIT_IMPORT_ROWS`, `LIMIT_RECEIPT_MB`, `LIMIT_SHOPPING_PER_DAY` | nothing, if they were empty; else the limits go back to the defaults |
| `ANTHROPIC_API_KEY`, `AI_MODEL_RECEIPTS`, `AI_MODEL_MEALS`, `AI_MONTHLY_LIMIT_USD`, `AI_CALLS_PER_DAY` | no receipt is read and every button for it is gone; a new key can be made in the Claude Console. What was spent this month moves with the database |
| `DEMO_OPEN`, `DEMO_MAX`, `DEMO_PER_NETWORK` | nothing, if they were empty; else the demo is on again with its default limits. Open demos do not move; they end |
| `GOOGLE_CLIENT_ID` | no Google sign-in until it is set |
| `BACKUP_REMOTE` and `/etc/sharelo/rclone.conf` (`rclone.conf`) | no copies of the backups off the server |
| `HC_BACKUP_URL`, `HC_DAILY_URL`, `HC_DEPLOY_URL` | no alarms from healthchecks.io |

All of them except `rclone.conf` are lines in `/opt/sharelo/.env`, so copying two files is enough.

## 1. New server: prepare Ubuntu

Create the server and run `bootstrap.sh`: [`docs/deploy.md`](deploy.md), sections 1 and 3. Skip section 2, the tunnel stays the
same one. Do not fill in `.env` and do not run `update.sh`.

Expected: it ends with `STOP: fill in /opt/sharelo/.env …`.

## 2. Laptop: copy the secrets

Straight from server to server; nothing is stored on the laptop:

```sh
ssh OLD sudo cat /opt/sharelo/.env | ssh NEW 'sudo install -m 600 /dev/stdin /opt/sharelo/.env'
ssh OLD sudo cat /etc/sharelo/rclone.conf | ssh NEW 'sudo install -m 600 /dev/stdin /etc/sharelo/rclone.conf'
ssh NEW 'sudo wc -l /opt/sharelo/.env; sudo stat -c "%a %n" /opt/sharelo/.env /etc/sharelo/rclone.conf'
```

Expected: the same number of lines as `.env` on the old server, and `600` before both files. Without `BACKUP_REMOTE` there is no
`rclone.conf`; skip that line.

## 3. New server: build the images

```sh
sudo deploy/move-in.sh --prepare
```

Expected: `== Ready. Nothing is running here yet.` after 5 to 10 minutes. The old server still runs. You can stop here and go on
another day.

## 4. Old server: stop and pack

**From here the app is down.**

```sh
sudo deploy/move-out.sh
```

Expected, in this order: `Stopping the app`, `Last backup`, then `OK: … tables, … expenses in … groups, … balances are the same in
the restored copy`, and at the end

```
== Done. This server stays stopped; its data stays where it is.
package: /var/backups/sharelo/sharelo-move-20270315T190000Z.tar
sha256: 3f1c…
```

Note both lines. If any step fails, the script starts the app here again by itself and nothing has happened; read the
message, fix it, and run it again.

## 5. Laptop: copy the package

```sh
ssh OLD sudo cat /var/backups/sharelo/sharelo-move-20270315T190000Z.tar | ssh NEW 'sudo install -m 600 /dev/stdin /var/backups/sharelo/move.tar'
```

Expected: no output. Step 6 checks that it arrived complete.

## 6. New server: restore and check

```sh
sudo deploy/move-in.sh /var/backups/sharelo/move.tar <sha256 from step 4>
```

Expected: `restored …: <N> expenses`, then the **same `OK:` line as in step 4**, then `== The data is here and the app answers.`
The tunnel and the daily jobs are still off here.

If it says that the receipt files are not complete: nothing was started. Copy the package again (step 5).

If it says that the restored copy is not what the old server had: nothing was started. Go back (below).

If it says that the database already has tables, for example after a first try that stopped half-way, put that database aside
and run step 6 again:

```sh
sudo $COMPOSE exec db psql -U sharelo -d postgres -c 'ALTER DATABASE sharelo RENAME TO sharelo_aside'
sudo $COMPOSE exec db createdb -U sharelo sharelo
```

It renames and deletes nothing. If Postgres says the database is being used, run `sudo $COMPOSE stop backend cron` first.

## 7. Old server: check that it is off

```sh
sudo $COMPOSE ps --status running --services
```

Expected: only `db`.

## 8. New server: go live

```sh
sudo deploy/move-in.sh --go-live
```

Expected: `== Live: https://<your host> runs on this server`. **The app is up again.** Cloudflare needs no change: the tunnel is the
same, only the machine at its end is new.

| It says | Meaning |
|---|---|
| `answered 200, not 530: a tunnel is still connected` (or 502) | the old tunnel still runs. Step 7, then `sudo $COMPOSE stop cloudflared` on the old server, and again |
| `does not answer at all` | this server cannot reach the internet or the address; `curl -I https://<your host>` shows why |

## 9. Check the new server

| Check | Expected |
|---|---|
| Open the app on your phone | you are still signed in; Balances and the last expenses are the ones you know |
| `sudo $COMPOSE ps` | `db`, `backend`, `cron`, `cloudflared` running |
| `sudo $COMPOSE exec cron /app/deploy/backup.sh` | `backup: …` without `no figures`; with R2: `copied and checked: …` |
| `sudo $COMPOSE exec cron /app/deploy/verify-backup.sh` | last line `OK: …` |
| `https://<your host>/admin/health/` | `verify_backup` is OK today, and alarms go to at least 1 device |
| Next morning after 08:15, the same page | all four jobs ran today |

Then delete the packages, they hold all your data: `sudo rm /var/backups/sharelo/move.tar` and
`sudo rm -r /var/backups/sharelo/move-in` on the new server, `sudo rm /var/backups/sharelo/sharelo-move-*.tar` on the old one.

## Go back

**Before step 8:** nothing was changed on the old server. On the new one `sudo $COMPOSE stop`, on the old one:

```sh
sudo deploy/move-out.sh --undo
```

Expected: `== The app runs on this server again.`

**After step 8:** people may already have added expenses on the new server, so `--undo` would lose them. Move in the other direction
instead: `sudo deploy/move-out.sh` on the new server; on the old one `sudo rm /var/lib/sharelo/move-hold`, put its database aside
(the two commands in step 6), then steps 5 to 9 with the servers swapped.

## Delete the old server

Not before the new one has done all of this: one week without an alarm, one Sunday check with `OK` in
`/var/log/sharelo/verify.log`, and, if you use R2, a backup from the new server in the bucket. Until then leave the old one stopped.

And not later than **14 days** after the move: the privacy page promises that deleted data is gone from the server after that time, and the
old server still holds all of it.
