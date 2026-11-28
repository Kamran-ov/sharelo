# Running Sharelo day to day

Routine admin on the server, one command each. Setup, backups and restore in depth live in
[`docs/deploy.md`](deploy.md). Every command runs in `/opt/sharelo` with `sudo`, and uses the
same two compose files:

```sh
cd /opt/sharelo
COMPOSE="docker compose -f compose.prod.yml -f deploy/compose.server.yml"
```

## Accounts

**Create an account** (the first one, or anyone, also while sign-up is closed). It asks for the
password twice; `--superuser` also lets that account open `/admin`:

```sh
sudo $COMPOSE exec backend python manage.py create_account --email you@example.com --name Kamran --superuser
```

**Reset someone's password** (the username is the email address):

```sh
sudo $COMPOSE exec backend python manage.py changepassword you@example.com
```

Password reset by email comes with the email service at release.

## Open or close registration

Closed (the default, `REGISTRATION_OPEN=false`): only people who opened a group's share link in
their browser, or who already joined a group as a guest, see **Create account**. Everyone else
can only sign in. Open: anyone can create an account.

```sh
sudo deploy/registration.sh open     # anyone may sign up
sudo deploy/registration.sh close    # back to invite-only
```

The script rewrites the one `REGISTRATION_OPEN=` line in `.env` and recreates the backend (a few
seconds), because a setting in `.env` is read only when the container starts. Check:
`curl -s https://$SHARELO_HOST/api/me` shows `"registration_open": true` or `false`.

## Import Splitwise history on the server

Three steps: dry run, import, check. The API key is passed for each command only and is never
written to `.env`. Start each line with a space so bash does not keep it in its history
(Ubuntu's default `HISTCONTROL=ignoreboth`). README "Import from Splitwise" explains `--group`,
`--into` and `--map`; use the same values in all three commands.

**1. Dry run** (writes nothing). Read its report and note the counts it prints:
`seen S / to create: expenses N, settlements P / skipped: existing E, deleted D, zero cost Z`.

```sh
 sudo $COMPOSE exec -e SPLITWISE_API_KEY=<your key> backend python manage.py import_splitwise --group <splitwise id> --into <sharelo id> --map <splitwise user>=<member id> --dry-run
```

**2. Import**: the same line without `--dry-run`. Its balance check must show no ✗ on the
group-currency lines.

**3. Check** (read-only, any time later too). It compares Splitwise with what we hold, line by
line, and exits 1 on any DIFF. `--json` prints the same as one JSON object.

```sh
 sudo $COMPOSE exec -e SPLITWISE_API_KEY=<your key> backend python manage.py check_splitwise --group <splitwise id> --into <sharelo id> --map <splitwise user>=<member id>
```

### What a clean check prints

- The last line is `Check: 0 DIFF`, and the exit code is 0 (`echo $?` prints `0`).
- `count expenses` = the dry run's `to create: expenses N` plus any of those rows that were
  already held (`skipped: existing`). On a first import into an empty group that is exactly N.
  `count payments` likewise equals `settlements P`.
- Deleted and zero-cost Splitwise rows appear only in `not imported by design: deleted D, zero
  cost Z`, with the same D and Z as the dry run's `skipped:` counts.
- Every group-currency `balance` line is `OK` or `OK (cent adjustment, sw ids …)`, with the same
  ids as the import's "Cent adjustments" list. Foreign-currency `balance` lines are `INFO not
  compared`. That is expected and not a failure: we converted those rows at ECB rates.
- `only in Splitwise: -` and `only ours: -`.

### What to do with a DIFF

Start from the ids: `only in Splitwise` (Splitwise has it live, we do not) and `only ours` (we hold
it live, Splitwise does not).

- **`count`, `year` and `balance` DIFF, ids only in Splitwise:** expenses added in Splitwise
  after the import. Re-run the import (step 2). It only adds the missing rows.
- **The id is only in Splitwise, but we deleted it in our app:** re-running the import will
  **not** bring it back, because a soft-deleted row keeps its id. If the delete was a mistake,
  undo it in our data. Otherwise accept the DIFF.
- **Ids only ours:** deleted in Splitwise after the import. Delete it in our app too if that
  was intended. Rows of **another Splitwise group** imported into this same group also show
  here. That is not a supported use: every such row is a DIFF by design.
- **A `category` DIFF alone:** an expense was recategorised in our app. Harmless.
- **A group-currency `balance` DIFF while every count and total is OK:** a share was edited on
  one side. Open that expense in both apps and compare who paid and who owes.
- A `year` or `category` DIFF in a foreign currency: the original amount differs. Compare that
  expense's amount in both apps.

## Backups

**Back up now:**

```sh
sudo $COMPOSE exec cron /app/deploy/backup.sh
```

It prints the file it wrote (`/var/backups/sharelo/sharelo-YYYY-MM-DD.dump`) and its size.
The newest 14 are kept. Restore is several careful steps on purpose:
[`docs/deploy.md`](deploy.md) "9. Restore a backup".

### After a rollback that restored the database

When a failed release had applied migrations, auto-deploy restored the pre-deploy backup and kept
the database as it was at the failure under another name (`deploy.log` names it). Anything typed
into the app during the failed deploy is only there. To look, then drop it once you are sure:

```sh
sudo $COMPOSE exec db psql -U sharelo -l                       # lists sharelo_failed_*
sudo $COMPOSE exec db psql -U sharelo -d sharelo_failed_<name> -c "SELECT id, description, created_at FROM ledger_expense ORDER BY id DESC LIMIT 20"
sudo $COMPOSE exec db dropdb -U sharelo sharelo_failed_<name>
```

## Deploys and version

**Deploy log** (one line per deploy, rollback or failure):

```sh
tail -n 50 /var/log/sharelo/deploy.log
```

**Running version:**

```sh
curl -s https://$SHARELO_HOST/api/me | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])'
sudo $COMPOSE exec backend printenv SHARELO_COMMIT
```

Settings in the app shows the same at the bottom.

## Alerts (email and Telegram, free)

[healthchecks.io](https://healthchecks.io) (free plan: 20 checks) tells you when a job fails or
does not run at all. Three jobs ping it: the nightly backup, the daily job (rates and recurring
expenses) and auto-deploy.

1. Sign up at healthchecks.io → your project → **Add Check**, three times:
   - `sharelo backup`: Schedule **Cron** `30 3 * * *`, time zone `Europe/Rome`, grace 1 hour.
   - `sharelo daily job`: Cron `0 6 * * *`, `Europe/Rome`, grace 1 hour.
   - `sharelo deploy`: **Simple**, period 30 days, grace 1 day (it pings only when a deploy runs;
     what matters is a `/fail`).
2. **Integrations → Email**: your address (on by default for the account email).
3. **Integrations → Telegram**: open the link it shows, press Start in the Telegram bot, and the
   chat is connected. Enable both integrations on all three checks.
4. Copy each check's ping URL (`https://hc-ping.com/<uuid>`) into `/opt/sharelo/.env`:

   ```sh
   HC_BACKUP_URL=https://hc-ping.com/<uuid of sharelo backup>
   HC_DAILY_URL=https://hc-ping.com/<uuid of sharelo daily job>
   HC_DEPLOY_URL=https://hc-ping.com/<uuid of sharelo deploy>
   ```

5. Apply: `sudo deploy/update.sh` (recreates the containers with the new values; `HC_DEPLOY_URL`
   is read by auto-deploy on its next run). Test: `sudo $COMPOSE exec cron /app/deploy/backup.sh`
   → the backup check turns green with a "start" and a "success" event.

Each job sends `/start`, then success or `/fail` with a short reason (for example
`pg_dump failed; no backup written`, `rolled back def5678→abc1234: health check failed`). An
empty URL sends nothing; a ping that cannot reach healthchecks.io never fails the job.

**Uptime check of the site** (catches "the server or tunnel is down", which no job can report):
[UptimeRobot](https://uptimerobot.com) free plan → **New monitor** → HTTP(s),
URL `https://$SHARELO_HOST/api/me`, interval 5 minutes → alert contacts: your email, and Telegram
(**My Settings → Alert Contacts → Telegram**, follow the bot link).

## Google sign-in

Optional; without it the Google button is simply not shown.

1. [Google Cloud console](https://console.cloud.google.com) → create a project (or pick one) →
   **APIs & Services → OAuth consent screen**: External, app name, your email.
2. **Credentials → Create credentials → OAuth client ID** → type **Web application** →
   **Authorised JavaScript origins**: `https://$SHARELO_HOST` (your real hostname). No redirect
   URI is needed (the button returns an ID token to the page).
3. Copy the client ID into `/opt/sharelo/.env`: `GOOGLE_CLIENT_ID=<id>.apps.googleusercontent.com`,
   then `sudo deploy/update.sh`.

With registration closed, Google sign-in follows the same rule as email: an existing account
(also one made with `create_account`) always signs in; a new Google account needs an opened
share link or open registration.

## Time zone

The containers run in `Europe/Rome` (`TIME_ZONE` in `.env`, default `Europe/Rome`): the daily job
runs at 06:00 and the backup at 03:30 Rome time, and "today" for recurring expenses is the Rome
date. Check with `sudo $COMPOSE exec backend date` (shows `CET` or `CEST`).

## Production checks after deploying ticket 025 (expected values)

Run these once after the release that brings sign-up control, alerts and the Rome time zone.
`$SHARELO_HOST` is your hostname; `$COMPOSE` as at the top of this page.

| Check | Command | Expected |
|---|---|---|
| Sign-up closed for strangers | `curl -s https://$SHARELO_HOST/api/me` (fresh, no cookies) | `"registration_open": false, "can_register": false` |
| Register refused without a link | In a private browser window, open the sign-in page | No **Create account**; a forced `POST /api/auth/register` answers `403` with `"code": "registration_closed"` |
| Register allowed with a link | Same private window: open a group's share link, then the sign-in page | **Create account** is shown; creating the account answers `201` |
| Rate limit per visitor | Phone on mobile data: 11 wrong passwords in a minute; then home Wi-Fi (another IP): the right password | 11th attempt `429` ("throttled") on the phone; home Wi-Fi signs in at once |
| Time zone | `sudo $COMPOSE exec backend date` and `sudo $COMPOSE exec cron date` | Both print `CET` (winter) or `CEST` (summer) |
| Log limits | `sudo docker inspect --format '{{json .HostConfig.LogConfig}}' $(sudo $COMPOSE ps -q)` | 4 lines, each `{"Type":"json-file","Config":{"max-file":"3","max-size":"10m"}}` |
| Alerts | healthchecks.io after the first night | `sharelo backup`: 2 events (start + success) at ~03:30 Rome; `sharelo daily job`: 2 events at ~06:00 Rome; `sharelo deploy`: events only after a merge to `main` |
| Pre-deploy dump | After the next deploy: `ls -l /var/backups/sharelo/predeploy.*` and `cat /var/backups/sharelo/predeploy.sha` | `predeploy.dump` and `predeploy.sha` with today's date; the sha is the deployed commit (`git -C /opt/sharelo rev-parse HEAD`) |
| No leftover rollback databases | `sudo $COMPOSE exec db psql -U sharelo -l` | No `sharelo_failed_*` row, unless `deploy.log` reports a rollback that restored the database |
