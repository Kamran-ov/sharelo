# Put Sharelo on a server

One small Ubuntu server runs the whole app (database, web app, daily jobs) with Docker. The
public address `https://sharelo.<your-domain>` comes through a **Cloudflare Tunnel**: the
server makes an outgoing connection to Cloudflare, so **no port is opened to the internet
except SSH (22)**. Backups run every night and can be copied off the server. When `main`
changes, the server deploys it by itself within 10 minutes.

You need: a Cloudflare account with your domain in it, an SSH key, about an hour.

All commands below run on the server unless it says otherwise. `$COMPOSE` is short for:

```sh
cd /opt/sharelo
COMPOSE="docker compose -f compose.prod.yml -f deploy/compose.server.yml"
```

---

## 1. Create the server

**Oracle Cloud Always Free (preferred, free):** Compute → Instances → Create instance.
- Image: **Canonical Ubuntu 24.04**. Shape: **Ampere (Arm) VM.Standard.A1.Flex**, 1 OCPU and
  6 GB RAM is plenty.
- Add your SSH public key.
- Networking: the default security list allows only SSH (22) inbound. Leave it like that; do
  **not** add 80 or 443.

**Any other VPS (about €6/month, x86 or Arm):** pick Ubuntu 24.04, add your SSH key, and in the
provider's firewall allow inbound **22 only**.

Then from your laptop: `ssh ubuntu@<server-ip>` (the user may be `root` on other providers).

## 2. Create the Cloudflare Tunnel

In the Cloudflare dashboard (on your laptop):
1. **Zero Trust → Networks → Tunnels → Create a tunnel** → type **Cloudflared** → name it
   `sharelo`.
2. On "Install and run a connector", choose **Docker**. The command shown contains
   `--token eyJ...`. Copy **only the long token** (everything after `--token `). Do not run
   the command; our compose file runs cloudflared for you.
3. **Public hostname** tab → Add a public hostname:
   - Subdomain: `sharelo`, Domain: your domain → this becomes `sharelo.<domain>`
   - Service: Type **HTTP**, URL **`backend:8000`**
   - Save. Cloudflare creates the DNS record itself.

## 3. Prepare the server (bootstrap)

```sh
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/Kamran-ov/sharelo.git /opt/sharelo
sudo /opt/sharelo/deploy/bootstrap.sh
```

`bootstrap.sh` installs Docker (from Docker's own repository), turns on automatic security
updates, sets the firewall (`ufw`) to allow only SSH, creates the folders
`/var/backups/sharelo`, `/var/log/sharelo`, `/var/lib/sharelo`, `/etc/sharelo`, installs the
auto-deploy timer, copies `deploy/env.server.example` to `/opt/sharelo/.env`, and **stops**
asking you to fill it in. Running it again is safe.

## 4. Fill in `.env`

```sh
sudo nano /opt/sharelo/.env
```

- `SECRET_KEY`: paste the output of
  `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
- `SHARELO_HOST`: `sharelo.<domain>` (no `https://`). The app's `ALLOWED_HOSTS` and
  `CSRF_TRUSTED_ORIGINS` are made from it automatically.
- `TUNNEL_TOKEN`: the token from step 2.
- `OPERATOR_NAME`, `OPERATOR_CONTACT`, `HOSTING`: who runs the server, an address to write to, and where it stands. The privacy
  page shows them to everybody (`docs/ops.md` "Privacy page and terms"). For a company also `OPERATOR_ADDRESS` and `OPERATOR_REGISTER`.
- `DEMO_OPEN=false` if strangers should not get a demo; without it the landing page offers one (`docs/ops.md` "Demo and landing page").
- Leave `ANTHROPIC_API_KEY` empty: reading receipts with Claude costs money and comes later, if at all (`docs/ops.md` "Reading receipts with Claude").
- Leave `BACKUP_REMOTE` empty for now (step 7).

## 5. First start

```sh
sudo /opt/sharelo/deploy/update.sh
```

It builds the images (the first build takes 5–10 minutes on a small Arm server), runs the
database migrations, starts everything and prints `deployed <commit> (<message>)`.

Check:

```sh
cd /opt/sharelo && sudo $COMPOSE ps
```

Four services are running: `db`, `backend`, `cron`, `cloudflared`, and the **PORTS column is
empty for all of them**. `sudo ss -tlnp` shows only `:22` on public addresses.

Open `https://sharelo.<domain>` on your phone.

## 6. Create the first account

Sign-up is **closed** by default (`REGISTRATION_OPEN=false`), so create your own account with
a command (it works while sign-up is closed; it asks for the password twice):

```sh
cd /opt/sharelo
sudo docker compose -f compose.prod.yml -f deploy/compose.server.yml exec backend \
  python manage.py create_account --email you@example.com --name Kamran --superuser
```

Sign in in the browser; your Home group is created when you make it. Invite your partner with
the group's share link (Settings): anyone who opens a share link may create an account even
while sign-up is closed. Opening sign-up for everyone, alerts and every other routine command:
[`docs/ops.md`](ops.md).

Settings also shows `Version <commit>, deployed <date>` (UTC) at the bottom.

## 7. Backups off the server (Cloudflare R2)

Every night at **03:30 Europe/Rome** the `cron` container writes
`/var/backups/sharelo/sharelo-YYYY-MM-DD.dump` and keeps the newest 14. A copy on the same
disk does not survive losing the server, so copy them to R2 (free up to 10 GB):

1. Cloudflare dashboard → **R2** → Create bucket `sharelo-backups`.
2. Bucket → **Settings → Object lifecycle rules** → delete objects after **90 days**, **only with the
   prefix `sharelo-`** (the script never deletes old dumps there). 90, because the server itself keeps
   only 14 days, and a mistake in the data is often noticed weeks later. Another number goes into
   `BACKUP_REMOTE_DAYS` too, because the privacy page states it. The rule must not cover
   `receipts/`: those files are copied once and stay in use (ticket 070). The script removes
   erased ones from there itself.
3. R2 → **Manage API tokens** → **Create Account API token** (not a *User* API token: that one stops
   working when its user leaves the account), permission **Object Read & Write**, only this
   bucket. Note the Access Key ID, Secret Access Key and the S3 endpoint
   (`https://<account-id>.r2.cloudflarestorage.com`).
4. On the server, write the rclone config (this file is never in git):

   ```sh
   sudo tee /etc/sharelo/rclone.conf >/dev/null <<'EOF'
   [r2]
   type = s3
   provider = Cloudflare
   access_key_id = <Access Key ID>
   secret_access_key = <Secret Access Key>
   endpoint = https://<account-id>.r2.cloudflarestorage.com
   acl = private
   no_check_bucket = true
   EOF
   sudo chmod 600 /etc/sharelo/rclone.conf
   ```

   `no_check_bucket`: this token may only read and write objects. Without the line rclone may try to create
   the bucket first and be refused.
5. In `.env` set `BACKUP_REMOTE=r2:sharelo-backups`, then give it to the container (a container keeps the
   values it was started with):

   ```sh
   cd /opt/sharelo && sudo $COMPOSE up -d --force-recreate cron
   ```

Any other rclone backend works the same way (Google Drive, Backblaze…): name the remote in
`rclone.conf` and point `BACKUP_REMOTE` at `<remote>:<folder>`.

Next to each dump lies `sharelo-YYYY-MM-DD.json`: what the database held at that moment (rows per table, sums, balances), used
by the restore check in section 9. It is copied and deleted together with its dump. If the backup line ends in `no figures`, the
backup itself is fine but cannot be checked; the lines above it say why.

Two limits of the copies in R2, both on purpose:

- A dump older than 14 days can name receipts that are gone. The script removes a receipt from R2 when no backup *on the server*
  names it any more.
- Dumps keep what was in the database that day. A deleted account can still be read in them for up to 90 days. The privacy page says so,
  and `watch_backups` raises the alarm when a dump is older (ticket 084).

### Check that a backup exists

Run one now instead of waiting for the night:

```sh
cd /opt/sharelo && sudo $COMPOSE exec cron /app/deploy/backup.sh
ls -l /var/backups/sharelo/
sudo $COMPOSE exec cron rclone ls r2:sharelo-backups
```

Expected: `backup: /var/backups/sharelo/sharelo-<today>.dump (<size> bytes), copied and checked:
r2:sharelo-backups`, the file is larger than 10 KB, and R2 lists the same name with the same size.
**Checked** means: today's dump and figures were read back from R2 and are the same in every byte; the
receipts have the same checksums. Without `BACKUP_REMOTE` that part of the line is missing.

If `backup.sh` exits with an error, it says why. The backup on the server is there in every one of these cases:

| It says | Meaning |
|---|---|
| `rclone copy to … failed` | R2 did not take the file: wrong token or endpoint, no network. rclone's own line above it says which |
| `the copy of … differs` / `is missing` | the file in R2 is not the one on the server. Run it again; if it stays, use another bucket |
| `the copy of … could not be read back` | it was sent, but R2 did not answer the comparison. Run it again |

Nightly runs are logged in `sudo $COMPOSE logs cron`. A failed copy also stops the next auto-deploy until a copy succeeds.

**Compare everything by hand**, all days that are still on the server. It reads the files back and changes nothing:

```sh
sudo $COMPOSE exec cron rclone check --one-way --download \
  --include 'sharelo-????-??-??.*' /var/backups/sharelo r2:sharelo-backups
```

Expected: `0 differences found`. `file not in S3 bucket` names a day from before R2 was set up, or one whose copy failed.

Every morning `watch_backups` asks R2 for the newest copy and sends a push when it is older than 36 hours or R2 does not answer
([`docs/ops.md`](ops.md) "Backups"). While `BACKUP_REMOTE` is empty, `/admin/health/` says `only on this server`.

### Email: the right Brevo key

The full setup is in [`docs/ops.md`](ops.md) "Email (Brevo)". Three things go wrong easily:

- `BREVO_API_KEY` is the **API key**; it begins with `xkeysib-`. The SMTP key, shown on the page next to it, does not work here.
- If Brevo asks for permissions, give the key **Transactional email** only.
- Brevo turns off a key that was not used successfully for **90 days**. Few people reset a password, so send a test mail **once a month**:
  `sudo $COMPOSE exec backend python manage.py send_test_email you@example.com`. It must print `sent via brevo`. A key that
  was turned off can be turned on again in Brevo.

## 8. How auto-deploy works

- A release is a merge of `develop` into `main` on GitHub. Nothing on GitHub needs secrets or
  access to the server.
- Every 10 minutes the systemd timer `sharelo-autodeploy` runs `deploy/autodeploy.sh` on the
  server. It runs on the server itself, not in a container, because a deploy recreates the
  containers (`docs/adr/003-server-deploy.md`).
- If `main` has a new commit, it: (1) takes a backup (no backup → no deploy), (2) runs
  `update.sh` for the new commit, (3) checks `https://<SHARELO_HOST>/api/health?db=1` answers
  200 within 60 s. That URL queries Postgres (`SELECT 1` and `django_migrations`) and answers 503
  if it cannot, so a release that boots without its database fails the check and rolls back
  (ticket 044). `/api/health` without `?db=1` is a liveness probe that touches nothing; both are
  answered before host validation and the https redirect (`sharelo/health.py`), so any Host
  header works.
- If the update or the check fails, it goes back to the previous commit, rebuilds and restarts
  it, and remembers the failed commit so it does not retry it every 10 minutes. The next push to
  `main` is tried normally.
- If the failed release **applied database migrations**, the database is put back too, before
  the old commit restarts: the live database is renamed `sharelo_failed_<commit>_<time>` (kept,
  never deleted automatically) and the backup taken just before the deploy
  (`/var/backups/sharelo/predeploy.dump`, only if its `predeploy.sha` names this release) is
  restored into a fresh `sharelo` (`docs/adr/004-rollback-restores-db.md`). Writes made during
  the failed deploy are only in the renamed database; [`docs/ops.md`](ops.md) "After a rollback
  that restored the database" says how to look at it and drop it.
- Only one run at a time (a lock); a manual `update.sh` uses the same lock.

**After every release, check it went out:**

```sh
tail -n 20 /var/log/sharelo/deploy.log
systemctl status sharelo-autodeploy.service
journalctl -u sharelo-autodeploy -n 100     # full output of the last runs (build logs)
```

`deploy.log` lines you can see:

| Line | Meaning |
|---|---|
| `deployed abc1234→def5678` | Release is live. Settings shows the new version. |
| `rolled back def5678→abc1234: health check failed (curl exit N)` | The new version did not answer; the old one runs again. |
| `rolled back …: update failed (exit N)` | Build or migration failed; the old one runs again. |
| `no migrations applied by def5678` | Rollback without touching the database. |
| `migrations applied by def5678: ledger.0042_x` | The database is restored before the rollback (next lines). |
| `restoring predeploy dump before rollback (live db kept as sharelo_failed_…)` / `restored predeploy dump` | The database is back at the pre-deploy backup. |
| `restore skipped: …` / `restore FAILED: …` then `…; old code runs on the new schema` (exit 2) | **Act now**: the old code runs on the new schema; restore by hand ("Restore"). |
| `rollback to abc1234 FAILED (exit N) after …; site may be down` | **Act now**, see below. |
| `backup failed (exit N); deploy of def5678 skipped` | Nothing changed; fix the backup first. |
| `backup failed: cron container not running (status restarting); deploy of def5678 skipped` | The `cron` container is down or crash-looping (status `restarting`, `exited`, `missing`, `unknown`), so no backup and no deploy; `sudo $COMPOSE logs --tail 50 cron` (ticket 047, and "Cron container crash-loop" below). |
| `fetch failed (exit N): …` | GitHub not reachable from the server; retried in 10 minutes. |
| `skipped: another run holds the lock` | A deploy was already running. |

A failed commit is logged **once**; later runs skip it silently until `main` moves. To try the
same commit again: `sudo rm /var/lib/sharelo/failed-commit`.

**Turn auto-deploy off:** `AUTODEPLOY=0` in `.env` (takes effect on the next run, no restart).
Deploy by hand with `sudo /opt/sharelo/deploy/update.sh`.

### Cron container crash-loop (ticket 047)

Before ticket 047 the `cron` image started supercronic by its bare name; as PID 1 its reaper
re-executes itself by that name relative to `/app` and dies with `Failed to fork exec: no such
file or directory`, so `cron` shows `Restarting (1)`, nightly backups stop and every
auto-deploy logs a skipped deploy. The release that fixes it is blocked by the same broken
pre-deploy backup, so it goes out **once by hand**:

```sh
cd /opt/sharelo
# 1. A backup now: `run` replaces the container's crashing command, so this works today.
sudo $COMPOSE run --rm --no-deps cron /app/deploy/backup.sh   # prints backup: /var/backups/sharelo/sharelo-<today>.dump (N bytes)
# 2. Deploy main by hand (same lock as the timer; build, migrate, up -d).
sudo deploy/update.sh
# 3. After 5 minutes: the checks in section 11 ("cron" rows).
```

### "rollback FAILED; site may be down"

1. `cd /opt/sharelo && sudo $COMPOSE ps` and `sudo $COMPOSE logs --tail 100 backend`.
2. `journalctl -u sharelo-autodeploy -n 200` shows which step failed (build, migrate, up).
3. Try the previous commit again by hand: `sudo deploy/update.sh <old commit>` (the commit is in
   the log line).
4. If the database is the problem, restore the backup taken just before the deploy ("Restore").

## 9. Restore a backup

**Does a backup restore?** This restores it into a temporary database, compares, and removes the temporary database. It never
touches the live one. It runs by itself every Sunday at 07:30:

```sh
cd /opt/sharelo
sudo $COMPOSE exec cron /app/deploy/verify-backup.sh                   # the newest backup, or add a file
```

The last line is the answer:

| Line | Meaning |
|---|---|
| `OK: 41 tables, 5012 expenses in 40 groups, 96 balances are the same in the restored copy` | the backup is good. Lines under `changed since the backup (not an error)` are what people did after it was taken; `FEWER` marks rows that only account deletion removes |
| `FAILED: the restored copy differs from the backup (N differences)` | the backup is wrong; the lines above name what. Take a new one and check again |
| `FAILED: the file has N bytes …`, `… SHA-256 …`, `the backup does not restore` | the file is cut off or damaged |
| `FAILED: … has no figures file next to it` | a backup from before ticket 068, or one that said `no figures`; take a new one |
| `FAILED: not enough disk space: …` | the temporary copy could fill the disk of the live database, so it was not made |
| `REFUSED: …` | wrong use, or another check is running; nothing was done |

It works as the database role `sharelo`, a superuser of this Postgres, which is what lets it create a database.

Since ticket 070 the check also reads every receipt photo and PDF: `FAILED: 1 receipt file is missing or damaged in the backup` (or
`in the app's folder`), with the receipt's number above it. The app's folder is the volume `receipts`; the copies are in
`/var/backups/sharelo/receipts/`. This brings back files that the app lost, and never replaces one:

```sh
sudo $COMPOSE exec cron python manage.py receipt_files restore --folder /var/backups/sharelo/receipts \
  --figures /var/backups/sharelo/sharelo-<day>.json          # prints: 214 receipts, 1 new
```

Copies only in R2: first `sudo $COMPOSE exec cron rclone copy r2:sharelo-backups/receipts /var/backups/sharelo/receipts`.

**Replace the live database** with a backup (afterwards run the command above for the same day):

```sh
sudo $COMPOSE stop backend cron
sudo $COMPOSE exec db dropdb -U sharelo sharelo
sudo $COMPOSE exec db createdb -U sharelo sharelo
sudo $COMPOSE run --rm cron /app/deploy/restore.sh /var/backups/sharelo/sharelo-2026-11-27.dump
sudo $COMPOSE start backend cron
```

`restore.sh` refuses a database that already has tables, an empty file, or a file that is not
a backup. It never overwrites data. A backup only in R2: first
`sudo $COMPOSE exec cron rclone copy r2:sharelo-backups/<file> /var/backups/sharelo/`.

To move everything to another server: [`docs/move-server.md`](move-server.md).

## 10. Change the hostname later

1. Cloudflare → Zero Trust → Tunnels → `sharelo` → Public hostname → edit it (or add the new
   one and delete the old one).
2. `.env`: `SHARELO_HOST=<new host>`.
3. `sudo /opt/sharelo/deploy/update.sh`.

Sessions are per hostname, so everyone signs in again once.

## 11. Production checks (expected numbers)

Run these after the first start and after any change to the server:

| Check | Expected |
|---|---|
| `sudo $COMPOSE ps` | 4 services running: `db`, `backend`, `cron`, `cloudflared`; the PORTS column is empty for all |
| `sudo ss -tlnp` | only `:22` listens on public addresses |
| `curl -sI https://sharelo.<domain>/api/me` (from your laptop) | `HTTP/2 200` |
| `curl -sI http://sharelo.<domain>/api/me` | `301` to the `https://` address |
| `sudo $COMPOSE ps cron`, 5 minutes after a start or deploy | STATUS `Up 5 minutes` or longer, never `Restarting` (ticket 047) |
| `sudo docker inspect -f '{{.RestartCount}}' $(sudo $COMPOSE ps -q cron)` | `0` |
| `sudo $COMPOSE logs cron \| head -5` | `process reaping disabled, not pid 1` and `read crontab: /etc/crontab`; no `level=fatal` |
| `sudo $COMPOSE exec cron /app/deploy/backup.sh` | one file `/var/backups/sharelo/sharelo-<today>.dump`, larger than 10 KB |
| the same command, with R2 set up | the line says `copied and checked: r2:sharelo-backups`, and there is no `ERROR` line |
| `ls /var/backups/sharelo/sharelo-*.dump \| wc -l` after 15 nights | `14` |
| After a merge to `main`, within 10 minutes | one `deployed <old>→<new>` line in `deploy.log`; Settings shows `Version <new short commit>` |
| `sudo $COMPOSE exec cron /app/deploy/verify-backup.sh` (section 9) | last line `OK: …` |

## Notes

- gunicorn runs with `--timeout 120` (ticket 046) so that a long Splitwise import is not killed at
  the default 30 s. Cloudflare still cuts any proxied request at about **100 s** (524), so the
  import page treats a lost answer as "may have finished" and offers Preview again. The 046
  production check in `docs/ops.md` times the household import and expects it to stay under
  60 s.

- The database password inside compose is the fixed internal `sharelo`. No port of the
  database (or of anything else) is reachable from outside the server.
- The app trusts the `X-Forwarded-Proto` header only because nothing but cloudflared can
  reach it. Never add `ports:` to `deploy/compose.server.yml`.
- The containers run in **Europe/Rome** (`TIME_ZONE`, `TZ`): the cron times (backup 03:30, daily
  job 06:00) and the app's "today" are Rome time. Backup file names, `deploy.log` and the
  Settings version date stay UTC.
