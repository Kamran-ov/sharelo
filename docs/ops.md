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

People who forgot their password reset it themselves: **Forgot password?** on the sign-in page
mails a link (valid 1 hour, single use). That needs the email service below; without it the
link only appears in `sudo $COMPOSE logs backend`, and the page says so.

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

**With email on, a new person gets a mail** (075): the form asks for name and address, the link in the
mail (24 hours) for the password. The page says "Check your inbox" for every address, also when the
mail could not be sent. So if somebody says no mail came: look at Brevo's log, then at
`sudo $COMPOSE logs backend | grep 'sign-up email failed'`. "Send again" works later, and
`create_account` always. Closing sign-up also stops links already sent, except those of people who
were invited by a share link that still works.

**At once, without a shell** (084): `/admin/accounts/` › **Close sign-up now**. It works from the next request. The page can only close
and reopen what `.env` allows; share links keep working.

## Accounts of strangers (ticket 084)

`https://<host>/admin/accounts/`, for superusers: how many accounts, sign-ups per day, storage and today's use of each, who is near a limit
(80 % or more). It shows addresses and numbers, no names, expenses or amounts.

**Block** signs the account out everywhere and refuses every new sign-in. Its groups and balances stay for the others, and its recurring rules
go on. The person is told to write to `OPERATOR_CONTACT`. A block is for the account: with a share link they can come back as a guest, so
replace that link too. **Unblock** gives everything back except the devices for notifications.

### Limits

| `.env` | Default | Counts |
|---|---|---|
| `LIMIT_GROUPS` | 100 | groups the account created |
| `LIMIT_GROUP_MEMBERS` | 50 | people in a group, also those who left |
| `LIMIT_EXPENSES_PER_DAY` | 300 | typed expenses since midnight, deleted ones too |
| `LIMIT_IMPORT_ROWS` | 10000 | new rows of one import, and of all imports since midnight |
| `LIMIT_RECEIPT_MB` | 500 | receipt files, deleted ones for 30 more days |
| `LIMIT_SHOPPING_PER_DAY` | 2000 | changes to **one group's** shopping list since midnight; they wait on the phone and go out later |

After a change: `sudo $COMPOSE up -d backend cron`. Anything but a whole number above 0 stops the app from starting. Lowering a limit deletes
nothing. What guests do counts for the account that made the group (ADR 039).

Accounts from before 084, accounts made with `create_account`, superusers, and accounts with **No limits** on the page have none. With 500 MB,
about 40 full accounts fill 20 GB. The app stops taking receipts below 2 GB free, whatever the limits say.

### Reading receipts with Claude

Also for meal ideas (096). Off until you enter a key. It costs money and sends photos, products and food rules to another company (ADR 043, 044), so read this first.

1. **Read Anthropic's [Commercial Terms](https://www.anthropic.com/legal/commercial-terms).** Whoever enters a key accepts them as the operator of this server. They say that the service is "not for consumer use", and that users must be told to check the answers (the app does).
2. In the [Claude Console](https://platform.claude.com/): a workspace for Sharelo only, **a monthly spend limit for it** (the same amount as below; this is the second wall), and a key in it.
3. In `.env`, then `sudo $COMPOSE up -d backend cron`:

| `.env` | Default | |
|---|---|---|
| `ANTHROPIC_API_KEY` | empty = off | never in a chat, a mail or a picture. A lost one: delete it in the Console and make another |
| `AI_MONTHLY_LIMIT_USD` | 5 | whole dollars, for the whole server and a month in UTC |
| `AI_CALLS_PER_DAY` | 20 | receipts and questions for meals, together, per account and day. One question can be two calls |
| `AI_MODEL_RECEIPTS` | `claude-haiku-5-5` | only a model that has a price in `backend/ai/prices.py`; any other stops the app from starting |
| `AI_MODEL_MEALS` | `claude-sonnet-5-6` | for meals. One call should cost about 4 cents, and $0.09 is reserved for it, so $5 is roughly 100 questions. `claude-haiku-5-5` costs a twentieth |

4. **Decide about the food rules before you switch anybody on** (issue #159). "Never use", diet and dislikes can say something about health or beliefs (GDPR, Article 9), and they are sent when *any* member asks. The person who asks has agreed. Whoever typed a rule has only read, next to the field, that it is sent. Is that basis enough for your server? The words are in
   `frontend/src/lib/aiConsent.ts` and `lib/legal.ts`.
5. `/admin/accounts/` › **Switch AI on** for each account that may use it. Nobody has it by default, you neither. These limits count for everybody, also for accounts with "No limits".

The same page shows the month's cost and calls, and the last failure: `http_401` = the key is wrong, `http_400` = also Anthropic's own spend limit, `http_429` = too many requests, `timeout`, `never_ended` = the server was restarted meanwhile. A call with an unknown end counts with its highest possible cost, so the page can show a little more
than the Console, never less.

**When Anthropic changes its prices**, change `backend/ai/prices.py` with its date. Until then the limit is counted with the old ones.
**To switch it off:** empty the key and restart. What was added to pantries stays.

### Accounts nobody uses

`run_daily` deletes an account that was never confirmed, never used and not signed in to for 22 days: a mail on day 22, the account on day 30
at the earliest. Any expense, rule, format or second person in a group keeps it. It prints `accounts reminded: N, deleted: N`. Without email
nothing is deleted.

### Privacy page and terms

`/privacy` and `/terms`. The words are in `frontend/src/lib/legal.ts`. **Read and approve both before you open sign-up**; they are a draft, not
legal advice. What differs per server comes from `.env`:

| `.env` | Example |
|---|---|
| `OPERATOR_NAME` | the name of the person or company that runs the server |
| `OPERATOR_CONTACT` | an address people can write to; it is public |
| `OPERATOR_ADDRESS` | optional, on one line: `Example Street 1, 20100 Milan`. Without it the page has no such line |
| `OPERATOR_REGISTER` | optional, the company number: `MI-1234567`. Without it the page has no such line |
| `HOSTING` | `Amazon Web Services, Frankfurt. Backups at Cloudflare R2`: who has the disk, and who has the second copy |
| `BACKUP_REMOTE_DAYS` | 90, the same number as the lifecycle rule in R2 |

`/admin/health/` says which are missing; the two optional ones never are. When the page says something else than what happens, the daily "Backup
problem" push says so (below).

**Before strangers can sign up** (090). The program cannot check these:

- Read both texts. The legal bases were drafted from the text of the GDPR, not by a lawyer.
- Name, and for a company also address and company number, are in `.env`.
- You have a data processing agreement with Cloudflare, with Brevo and with the company that has the server.
- For each company in the United States that the page names: is it on the list at `dataprivacyframework.gov`, or do its terms hold the standard
  contract clauses? The page tells people to ask you.
- Google's button: with `GOOGLE_CLIENT_ID` the sign-in page loads it from Google before anybody presses it. The page gives an interest as the
  basis. That is the weakest point; leave `GOOGLE_CLIENT_ID` empty if you are not sure.

### A request about personal data

The page promises an answer within **one month** (two more if it is difficult, said within the first), free of charge (GDPR, Article 12).
First make sure that you write to the right person: answer to the address of the account, or ask something only that person can know.

| They want | Do |
|---|---|
| A copy | Account › Download. What the file leaves out: the queries below |
| Their name corrected or removed | the command below; `--to "Person 3"` removes it and keeps every balance |
| An expense corrected | anybody in the group can |
| Everything deleted | Account › Delete. Names in shared groups stay: change them with the command. Descriptions and notes that name the person are changed in the group |
| To object, or have the use limited | decide, and answer with the reason. Blocking the account stops its use and keeps the data |

There is no command that removes bank rows of a deleted account from a shared group. No member sees them.

A name cannot be changed in the app. Find it, then change it in one group, or for an account everywhere:

```sh
sudo $COMPOSE exec backend python manage.py correct_name --find "Bea"
sudo $COMPOSE exec backend python manage.py correct_name --member 12 --to "Beatrice"
sudo $COMPOSE exec backend python manage.py correct_name --email bea@example.com --to "Beatrice"
```

It writes names and nothing else. If one group already has the new name, nothing changes at all. The old name stays in the backups for as long as
the page says.

What the download leaves out, for one address (`sudo $COMPOSE exec db psql -U sharelo`):

```sql
-- request: waiting bank rows
SELECT r.date, r.amount_cents, r.currency, r.description, r.hints FROM importers_pendingbankrow r JOIN ledger_member m ON m.id = r.uploaded_by_id JOIN accounts_profile p ON p.id = m.profile_id JOIN auth_user u ON u.id = p.user_id WHERE u.email = 'bea@example.com';
-- request: shop rules
SELECT s.match_text, s.action, s.deleted_at FROM importers_shoprule s JOIN ledger_member m ON m.id = s.created_by_id JOIN accounts_profile p ON p.id = m.profile_id JOIN auth_user u ON u.id = p.user_id WHERE u.email = 'bea@example.com';
-- request: Splitwise matches
SELECT s.sw_key, s.placeholder_name, s.updated_at FROM importers_splitwisepersonmap s JOIN accounts_profile p ON p.id = s.owner_id JOIN auth_user u ON u.id = p.user_id WHERE u.email = 'bea@example.com';
-- request: devices
SELECT d.id, d.endpoint FROM accounts_pushsubscription d JOIN accounts_profile p ON p.id = d.profile_id JOIN auth_user u ON u.id = p.user_id WHERE u.email = 'bea@example.com';
```

### Demo and landing page

Ticket 085, `docs/adr/040-demo-in-its-own-schema.md`. Whoever is not signed in gets the landing page at `/`. "Try the demo" opens a copy of an invented household. It is a Postgres schema `demo_…` of its own, ends after 24 hours and is in no backup.

| `.env` | Meaning |
|---|---|
| `DEMO_OPEN=false` | no demo, and no button for it. Demos that are open go on until they end |
| `DEMO_MAX` | how many at the same time (50); each takes about 3 MB on the disk |
| `DEMO_PER_NETWORK` | how many of these for one network (10). Phones of one mobile provider can share an address |

`cron` runs `manage.py demos` every 10 minutes: it drops what has ended and makes the day's data. If a demo is older than 25 hours, the daily "Backup problem" push says so; look at `sudo $COMPOSE logs cron`. To drop all of them at once:
`sudo $COMPOSE exec backend python manage.py shell -c "from sharelo.demo import demos; demos.drop_all()"`.

**Read and approve before release:** the text of the landing page (`frontend/landing.html`), and "The demo" on `/privacy`. The pictures come from the demo: `make landing-shots`, look at them, commit `frontend/public/landing/`.

## Import Splitwise history on the server

Three steps: dry run, import, check. The API key is passed for each command only and is never
written to `.env`. Start each line with a space so bash does not keep it in its history
(Ubuntu's default `HISTCONTROL=ignoreboth`). [import.md](import.md#splitwise-on-the-command-line) explains `--group`,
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

## Exchange rates

Where a rate comes from (ticket 049, `docs/adr/014-rate-sources.md`), in this order:

1. **Fixed** — a currency replaced by the euro, on and after its date (BGN 1.95583 from
   2026-01-01, HRK 7.53450 from 2023-01-01, and SIT, CYP, MTL, SKK, EEK, LVL, LTL). Code only
   (`ledger/services/rates.py:EURO_CONVERSION_RATES`), never in the table.
2. **The table** `ledger_exchangerate`, one row per (date, currency), precedence
   **ecb > secondary > manual**:
   - `ecb` — the ECB reference rates (29 currencies), `run_daily` every morning;
   - `secondary` — currencies the ECB does not publish (VND, …) from the free daily files
     `https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@YYYY-MM-DD/v1/currencies/eur.min.json`
     (fallback `https://YYYY-MM-DD.currency-api.pages.dev/v1/currencies/eur.min.json`), history
     from 2024-03-02; never used for an ECB currency;
   - `manual` — a rate someone typed during a Splitwise import because no source had that day.
     It is shared by every group, answers **only its own date**, and is replaced by the
     provider's value as soon as a fetch reaches the provider for that day.
   `ecb` and `secondary` rows also answer up to 7 days later (weekends, holidays).
3. Otherwise `no_rate`.

Expenses keep the rate they were saved with (`rate_used`); a later change in the table moves only
Home/Insights figures of that day.

Commands (server: `sudo $COMPOSE run --rm backend python manage.py …`):

- `fetch_rates` — the ECB's latest day; `fetch_rates --since 2015-01-01` the whole ECB history.
- `fetch_rates --currency VND --since 2026-04-01 --until 2026-05-10` — fill that currency's
  missing days (ECB currencies from the ECB, others from the provider); prints
  `"<n> days fetched, <m> still missing"`. At most 400 provider days per run: run it again for
  the rest.

The Splitwise imports fetch the rates they lack by themselves (at most 30 s per request). When a
day is still missing, the preview says "No exchange rate for VND on N day(s) between …" and asks
for **one rate per currency** ("1 EUR = … VND"); Import stays off until every row has a rate. A
note "Insights for this trip will need rates for …" (`home_rates_missing`) does not block the
import: fill those days with `fetch_rates --currency …` above.

Find and delete a wrong typed rate (the next provider fetch, or a typed rate, can then fill it):

```
sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import ExchangeRate as E; print(list(E.objects.filter(source='manual').values_list('currency','date','rate_to_eur')))"
sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import ExchangeRate as E; print(E.objects.filter(source='manual', currency='VND', date='2026-04-10').delete())"
```

## Daily job by hand

`cron` runs it at 06:00 (Rome time). It fetches exchange rates and creates every recurring expense that is due, also for missed days.
Running it twice creates nothing twice:

```sh
sudo $COMPOSE exec backend python manage.py run_daily
```

It prints what it did and fails only when a rule failed. A failed download of rates is logged and does not stop the rest.

## Backups

**Back up now:**

```sh
sudo $COMPOSE exec cron /app/deploy/backup.sh
```

It prints the file it wrote (`/var/backups/sharelo/sharelo-YYYY-MM-DD.dump`) and its size.
The newest 14 are kept. Restore is several careful steps on purpose:
[`docs/deploy.md`](deploy.md) "9. Restore a backup".

**Do they restore?** Every Sunday at 07:30 the newest backup is restored into a temporary database and compared (same section).
Results: `/var/log/sharelo/verify.log`, and `https://$SHARELO_HOST/admin/health/` for superusers, with the state of all daily jobs.

Every morning at 08:15 `watch_backups` looks at them. It sends superusers a push "Backup problem", once a day while it lasts, if:

| The push says | Do |
|---|---|
| `The restore check failed: …` | the reason is in the message and in `verify.log`; `docs/deploy.md` section 9 explains each one |
| `The restore check has never run`, or `last ran N days ago` | run it by hand: `sudo $COMPOSE exec cron /app/deploy/verify-backup.sh` |
| `The newest backup off the server is N hours old` (more than 36), or `There is no backup off the server` | the copy to R2 fails: a backup by hand says why (`docs/deploy.md` section 7) |
| `The backups off the server cannot be read` | R2 did not answer or refused: `sudo $COMPOSE logs cron`, look for `rclone`. A token that was removed or `rclone.conf` are the usual reasons |
| `<name> is still on this server, but the privacy page says 14 days` (084) | an old dump or move package: delete the named file. After days without backups the old ones stay longer; that ends by itself |
| `<name> is still off the server, but the privacy page says 90 days` | the lifecycle rule in R2 is missing or has another number (`docs/deploy.md` section 7) |
| `sharelo_failed_… is still as a database, but …` | a rollback set it aside: look, then drop it (next section) |
| `The newest backup is N hours old` (more than 36), or `There is no backup` | `sudo $COMPOSE logs --tail 100 cron`, then a backup by hand |

The push needs a superuser with notifications turned on in Settings; the health page says when there is none. It cannot report that
`cron` or the whole server is dead. healthchecks.io does that (below), so keep the backup check there.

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

## Email (Brevo)

Sign-up, password reset and "Verify your email" mails go through Brevo's free plan (300 emails a day).
Without `BREVO_API_KEY` the app works and writes each email to the backend log instead, and the
backend logs one warning per worker at start: `BREVO_API_KEY is empty: …`.

1. Create a free account at [brevo.com](https://www.brevo.com) (no card needed).
2. **Senders, Domains & Dedicated IPs → Domains → Add a domain**: your domain (the one in
   `SHARELO_HOST`, or its parent). Brevo shows the records to add; choose to add them manually.
3. In **Cloudflare → your domain → DNS → Records**, add exactly what Brevo shows:
   - the **Brevo code** `TXT` record (`brevo-code:…`) on the domain;
   - the **DKIM** record(s) (`TXT` on `mail._domainkey`, or the `CNAME`s Brevo lists) — set any
     `CNAME` to **DNS only** (grey cloud), never proxied;
   - **SPF**: if the domain has no `TXT` starting with `v=spf1`, add `v=spf1 include:spf.brevo.com ~all`;
     if it has one, add `include:spf.brevo.com` into that record (a domain must have only one SPF record);
   - the **DMARC** `TXT` on `_dmarc` that Brevo suggests (e.g. `v=DMARC1; p=none; rua=mailto:…`),
     unless one exists.
   Back in Brevo press **Authenticate**; wait until the domain shows **Authenticated** (minutes,
   sometimes an hour).
4. **Senders → Add a sender**: `no-reply@<your domain>`, name `Sharelo`.
5. **SMTP & API → API keys → Generate a new API key**, name it `sharelo`. Copy it once. Which key, its
   permission, and the monthly test that keeps it alive: [`docs/deploy.md`](deploy.md) "Email: the right Brevo key".
6. In `/opt/sharelo/.env`:
   ```sh
   BREVO_API_KEY=xkeysib-…
   EMAIL_FROM=Sharelo <no-reply@your.domain>
   ```
   then `sudo deploy/update.sh`. A key without `EMAIL_FROM` makes the backend refuse to start (the
   deploy rolls back and `deploy.log` says why).
7. Send a test (the logo and link use `https://<SHARELO_HOST>`; `--origin https://…` overrides):
   ```sh
   sudo $COMPOSE exec backend python manage.py send_test_email you@example.com
   ```
   It prints `sent via brevo, message id <…>`. A Brevo refusal prints its status and reason
   (`401` = wrong key, `400 … sender` = sender not added or domain not authenticated) and exits 1.

Limits: 5 reset mails per hour per address and per visitor, and separately 5 verification mails
and 5 sign-up mails; the 6th gets "Too many requests. Try again in an hour." To rotate the key: generate a new one in
Brevo, put it in `.env`, `sudo deploy/update.sh`, then delete the old key in Brevo.

## Push notifications

Push is off until the three `VAPID_*` keys are set; without them Settings shows no
"Notifications" section. One of them set without the others, a subject that is not `mailto:` or
`https://`, or a public key that does not belong to the private key makes the backend refuse to
start (the deploy rolls back and `deploy.log` says why).

1. Generate the key pair once (keep it: a new pair silently ends every existing subscription):
   ```sh
   sudo $COMPOSE run --rm backend python manage.py generate_vapid_keys
   ```
   It prints `VAPID_PUBLIC_KEY=…` and `VAPID_PRIVATE_KEY=…`.
2. Put both lines in `/opt/sharelo/.env` with `VAPID_SUBJECT=mailto:<your address>` (push
   services contact this address if something is wrong), then `sudo deploy/update.sh`.
3. On each phone: open Sharelo → Settings → Notifications → **Enable on this device**.
   **iPhone:** push works only in the installed app — Safari → Share → **Add to Home Screen**
   (iOS 16.4 or later), open Sharelo from the Home Screen, then enable. In a Safari tab the
   section shows that hint instead of the button.

What is sent: an expense someone else adds through the app (not imports, bank review or
recurring rules), a payment involving you that someone else records, budget alerts (80 % and
over, once each per budget per month or year; a personal budget's only to its owner) and the Monday summary (off by default). The cron line
`0 8 * * * python manage.py send_notifications` sends the scheduled ones at 08:00 Rome.

### How to tell it works (expected values)

| Check | Command | Expected |
|---|---|---|
| Keys loaded | `sudo $COMPOSE exec backend python manage.py shell -c "from django.conf import settings; print(settings.PUSH_ENABLED)"` | `True` |
| Job ran | `sudo $COMPOSE exec backend python manage.py shell -c "from ledger.models import JobRun; print(JobRun.objects.get(name='send_notifications').last_run_at)"` | today, a few seconds after 08:00 Rome (07:00/06:00 UTC) |
| A push reached a phone | Enable on phone A, add an expense from phone B, then `sudo $COMPOSE exec backend python manage.py shell -c "from accounts.models import PushSubscription as P; [print(s.profile_id, s.user_agent[:40], s.last_success_at) for s in P.objects.all()]"` | A's row has `last_success_at` within the last minute; A's phone shows "B added … 12.34" |
| Weekly summary | after a Monday, `… shell -c "from accounts.models import NotificationSent as N; print(N.objects.filter(key__startswith='weekly:').count())"` | one row per person with the weekly summary on and a device, per Monday since deploy |

A device that uninstalled the app or revoked permission disappears by itself (the push service
answers 404/410 and the row is deleted). Signing out deletes this device's subscription first.

**When a scheduled push fails (ticket 044).** A budget alert or weekly summary is recorded in
`accounts_notificationsent` only for a person at least one of whose devices accepted it. If every
device failed (push service down, 5xx), the record is removed again and the next run retries:
- a **budget alert** is retried the next morning, for the state the budget is in then, within the
  same month; once the month ends, last month's unsent alert is dropped;
- the **weekly summary** runs on Monday and again on Tuesday for whoever Monday did not reach (same
  week, same text); from Wednesday nothing is sent for that week. A device first enabled on a
  Tuesday morning therefore gets the previous week's summary that day.
A group whose figures cannot be computed (for example `no_rate` for a linked foreign trip) is
skipped and logged; every other group still gets its pushes, and the job ends with an error that
names the skipped groups (cron log, `JobRun` is still written).

**Who gets a push.** Expense and payment pushes go to the group's members who have an account,
whatever their Home link says: an inactive link only takes the trip out of that person's Home
figures. A deleted account gets nothing (its member stays as a guest; its devices are gone).

**Email off banner.** Settings shows "Email is off on this server…" in red when the site is served
over https and `BREVO_API_KEY` is empty (`/api/me` `email_enabled: false`): password reset and
verification links are then **not sent at all**, and not in the log either (067). To set a password without mail:
`sudo $COMPOSE exec backend python manage.py changepassword <email>`.

## Time zone

The containers run in `Europe/Rome` (`TIME_ZONE` in `.env`, default `Europe/Rome`): the daily job
runs at 06:00, push notifications at 08:00 and the backup at 03:30 Rome time, and "today" for recurring expenses is the Rome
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

## Production checks after deploying ticket 028 (expected values)

Run these after the release that brings email. `$SHARELO_HOST` and `$COMPOSE` as above. Checks 3
and 6 use this helper (it gets a CSRF cookie first, as the app does), pasted once into the shell:

```sh
reset_req() {  # usage: reset_req you@example.com  → prints the HTTP status
  curl -s -c /tmp/sharelo.jar -o /dev/null "https://$SHARELO_HOST/api/me"
  curl -s -b /tmp/sharelo.jar -o /dev/null -w '%{http_code}\n' \
    -H "X-CSRFToken: $(awk '/csrftoken/ {print $7}' /tmp/sharelo.jar)" \
    -H "Origin: https://$SHARELO_HOST" -H "Referer: https://$SHARELO_HOST/" \
    -H 'Content-Type: application/json' -d "{\"email\": \"$1\"}" \
    "https://$SHARELO_HOST/api/auth/password-reset"
}
```

| # | Check | Command | Expected |
|---|---|---|---|
| 1 | Test mail through Brevo | `sudo $COMPOSE exec backend python manage.py send_test_email <your address>` | Prints `sent via brevo, message id <…>`, exit 0; the mail arrives within a minute, **not in spam**, **the logo is visible** (image from `https://$SHARELO_HOST/icons/icon-192.png`) and its button opens the sign-in page; Gmail → ⋮ → **Show original** shows `SPF: PASS`, `DKIM: PASS` with your domain, `DMARC: PASS` |
| 2 | Warning while no key is set (before step 6 of "Email (Brevo)") | `sudo $COMPOSE logs backend \| grep -c 'BREVO_API_KEY is empty'` right after a deploy | `2` (one per gunicorn worker, `--workers 2`); `0` once the key is set and redeployed |
| 3 | Same answer, mail only for real accounts | `reset_req nobody-<random>@example.com`, then `reset_req <your address>`; look at Brevo **Transactional → Logs** after each | `200` and **0** new log entries; then `200` and exactly **1** new entry (to your address) |
| 4 | The link works and ends other sessions | Open the mail from check 3 on the laptop; set a new password; then refresh the app on your phone (signed in before) | The link is `https://$SHARELO_HOST/reset/…`; saving lands on **Groups** signed in; the phone shows the sign-in page |
| 5 | Single use | Open the same link again and save a password | "This link has expired or was already used." |
| 6 | Limit | `reset_req <a second address of yours>` six times in a row (a fresh address, so check 3's request does not count) | `200 200 200 200 200 429` |
| 7 | Old limit rows are cleaned | `sudo $COMPOSE exec db psql -U sharelo -tAc "SELECT count(*) FROM accounts_emailrequest WHERE created_at < now() - interval '1 hour'"` right after any request | `0` |
| 8 | Google accounts count as verified | `sudo $COMPOSE exec db psql -U sharelo -tAc "SELECT count(*) FROM accounts_profile WHERE google_sub IS NOT NULL AND email_verified_at IS NULL"` | `0` |
| 9 | Verify banner | Sign in with an email-only account → any group's **Settings** → **Send link** → open the mail's link | Banner "Verify your email address." until the link is opened, then "Email verified" and no banner; Brevo's daily count stays far under 300 |

## Production checks after deploying ticket 030 (expected values)

The 030 release runs one data migration (`importers/0004_learn_merchants`): every bank row
already decided Shared or Personal is replayed into the new merchant memory. Run this once right
after the deploy, **before** anyone uses Forget (a Forget makes the first number smaller, which
is correct). The equality holds only right after the migration: any later Forget leaves more
decided keys than live memories, so this is a one-time check, not a recurring one. `$COMPOSE` as
at the top of this page.

| Check | Command | Expected |
|---|---|---|
| Every decided shop was learned | `sudo $COMPOSE exec backend python manage.py shell -c 'from importers.models import PendingBankRow as R; from importers.banks.shop_rules import row_text as t; from ledger.models import Group as G, MerchantMemory as M; from ledger.services.merchants import merchant_key as k; [print(g.id, g.name, M.objects.filter(group=g).count(), len({k(t(r)) for r in R.objects.filter(group=g, status__in=["shared","personal"], expense__deleted_at__isnull=True)})) for g in G.objects.order_by("id")]'` | One line per group: `<id> <name> <a> <b>` with **a = b** on every line (`0 0` for a group where no bank row was ever decided) |
| Learned shops are visible | Open a group's **Settings** | Under **Shop rules**, **Learned shops** lists as many entries as `a` above for that group |

The migration's reverse is a no-op: a rollback past it keeps the memories until
`importers/0003` (link columns) and `ledger/0011` (the table) are reversed; nothing else changes.

## Production checks after deploying ticket 031 (expected values)

No migration. These checks compare the new Insights cards with the pages they summarise.
`$COMPOSE` as at the top of this page. `<home id>` is the main group's id (the number in
`/g/<id>/` when Home is open).

| Check | Command / where | Expected |
|---|---|---|
| Subscriptions = Recurring page by hand | Open **Recurring** in Home and in every linked trip. For each rule that is not paused and has not ended, take amount × 12 (monthly) or × 1 (yearly), then our part of it under the rule's split (a flatmate's or guest's part is not ours; both partners' parts are). Add them up | Equals the **Subscriptions** card's "… / year" on Insights to the cent. "… / month" is that ÷ 12, rounded half-even. A foreign trip's rule is converted at today's rate, so compare that line on its own |
| Same figure from the server | `sudo $COMPOSE exec backend python manage.py shell -c 'from django.utils import timezone; from ledger.models import Group; from ledger.services import subscriptions; from ledger.services.insights import Scope; rows = subscriptions.subscriptions(Scope(Group.objects.get(pk=<home id>), home=True), timezone.localdate()); [print(r.description, r.frequency, r.cents) for r in rows]; print("total", sum(r.cents for r in rows))'` | One line per active rule, then `total <cents>` = the card's yearly figure × 100. No paused rule is listed |
| A shop's visits = its list | On Insights, note **Top shops**' first shop and "N visits", then tap it | The Expenses page opens in Home with a "Shop: …" chip and lists exactly N expenses, every one dated inside the period shown on the chip |

## Production checks after deploying ticket 032 (expected values)

Migration `ledger 0012` installs the `unaccent` and `pg_trgm` extensions, two SQL functions, the
`Expense.merchant_key` column (backfilled) and two indexes. `$COMPOSE` as at the top of this page.

| Check | Command / where | Expected |
|---|---|---|
| Extensions installed | `sudo $COMPOSE exec db psql -U sharelo -tAc "SELECT extname FROM pg_extension ORDER BY 1"` | lists `pg_trgm` and `unaccent` (and `plpgsql`) |
| Every expense has its shop key | `sudo $COMPOSE exec db psql -U sharelo -tAc "SELECT count(*) FROM ledger_expense WHERE merchant_key = '' AND description <> ''"` | `0` |
| The index survives a restore | after the next nightly backup, `deploy/restore.sh` into a scratch database (see Backups), then `psql -tAc "SELECT indexname FROM pg_indexes WHERE indexname = 'expense_search_trgm'"` there | `expense_search_trgm` (a restore runs with an empty `search_path`; the functions are schema-qualified for this) |
| Search is fast on the real history | Expenses in Home, type "esselunga" | the list and the result bar answer in well under a second (target < 300 ms for the request; not measurable before deploy) |
| A search total by hand | Search a shop you know, set This year | "N expenses · total" equals the rows below added up; "our share" equals the Insights category figure only when the filter is a category and dates (a shop search is not a category) |

## Production checks after deploying ticket 035 (expected values)

The Splitwise CSV import was built against the layout described in ticket 035 and hand-written
fixtures (`backend/tests/fixtures/splitwise_csv/`). Nobody has run it on a real export yet
(issue #49). Before relying on it, with a real export of one group:

1. Create a **test group** in the export's currency. Upload the file and match the people. On
   the preview, the "Splitwise" column must equal, to the cent, the balances the Splitwise app
   shows for that group. For example, "Sam owes you €356.25" means you +356.25 and Sam −356.25.
   Every person must show ✓ Equal.
2. Counts: new expenses + new payments + skipped = the file's data lines (all lines minus the
   header, blank lines and the `Total balance` lines). "Skipped" must equal the personal
   expenses you know of (rows that are 0.00 for everyone).
3. Import. The Balances page must show the same amounts as step 1. In the database,
   `ImportBatch.rows_seen` must equal the data lines of step 2.
4. Upload the same file again: "0 new rows: nothing new in this file", and Import disabled.
5. Next month, upload a fresh export: new rows = the rows added in Splitwise since then, and
   every person still shows ✓.

If step 1 shows ✗ or a format error, keep the test group and attach the anonymised file to
issue #49. `check_splitwise` (026) compares only **API** imports. On a CSV-imported group it
reports every row as `only ours`, which is expected.

## Production checks after deploying ticket 036 (expected values)

Solo groups are computed from the member count, so the deploy switches every existing
one-member group to the solo UI with no migration and nothing rewritten (ADR 007).

1. **Before** the deploy, count the groups that will turn solo:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM ledger_group g WHERE (SELECT count(*) FROM ledger_member m WHERE m.group_id = g.id) = 1"
   ```
   Write the number down (Home and the shared trips have 2+ members, so they are not in it).
2. **After** the deploy, the same query gives the same number, and the groups list of the
   people concerned shows "just you" on exactly those groups. Home shows no "just you" and keeps
   its Balances tab.
3. Nothing was rewritten: `SELECT split_type, count(*) FROM ledger_expense GROUP BY 1` is the same
   before and after the deploy (only a later amount edit in a solo group turns a row `personal`).

## Production checks after deploying ticket 040 (expected values)

Migration `importers 0005` only widens the bank-row status check (adds `linked`) and adds a
partial unique index; no row is rewritten. "Possibly added by hand" is computed on each read
(ADR 009), so nothing is backfilled.

1. **Before and after** the deploy, the row counts per status are identical and there is no
   `linked` row yet:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT status, count(*) FROM importers_pendingbankrow GROUP BY 1 ORDER BY 1"
   ```
2. Open Bank import as the person who uploaded the statements. The chips must agree with
   check 1 for that person's rows: **To review** = their `pending`, **Done** = `shared` +
   `personal` (+ `linked`, 0 today), **Skipped** = `skipped`; **Suggested** + **Possibly added**
   ≤ **To review**.
3. Pick one purchase that was typed by hand on the phone and is also still pending from a
   Revolut/Wise file. It shows "Looks like … you added by hand". Before tapping Link, note
   `GET /api/groups/<id>/balances/`; tap **Link**: the balances are identical to the cent and
   the Expenses list has the same number of rows. Undo puts the row back and leaves the
   hand-typed expense in the list.
4. **Bulk on a real month:** the button's total equals the sum of the amounts on the
   **Suggested** chip. After Add, the Expenses list has exactly "N added" new rows and every
   member's balance moved by the split each row's rule or history shows; refused rows are still
   on **To review**.

## Production checks after deploying ticket 041 (expected values)

Migration `ledger 0013` adds two nullable/blank columns and an index to `ImportBatch`; no row is
rewritten and no bank row is re-keyed. Mapped formats arrive with 042, so these checks use
Revolut/Wise only.

0. **Before** the deploy, note the number of pending Revolut rows the new "maybe imported
   before" flag will mark (N):
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(DISTINCT r.id) FROM importers_pendingbankrow r JOIN importers_pendingbankrow e ON e.group_id = r.group_id AND e.uploaded_by_id = r.uploaded_by_id AND e.source = r.source AND e.date = r.date AND e.amount_cents = r.amount_cents AND e.currency = r.currency AND e.import_batch_id < r.import_batch_id AND e.id <> r.id WHERE r.status = 'pending' AND r.external_id LIKE 'rv:%'"
   ```
   and the id fingerprint (F):
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*), md5(string_agg(external_id, ',' ORDER BY id)) FROM importers_pendingbankrow"
   ```
1. **After** the deploy, F is identical (no row was re-keyed).
2. The **Possibly added** chip grows by exactly N minus the rows that were already flagged
   "added by hand" (040). Any other difference is a bug.
3. Re-upload last month's Revolut CSV that is already imported → the page says "This file was
   already uploaded on <day of the first upload>"; `ImportBatch` count unchanged.
4. Upload the same file with one line removed in a text editor → "0 new, … already imported".
5. `python manage.py stage_bank_file <file> --group <g> --member <m> --dry-run` on that file →
   `would create 0` and "this exact file was already uploaded on <date>".
6. Upload a fresh export with **Import from** set to the 1st of the month → the line ends with
   "N before the start date" where N = the export's money-out rows dated before it.

## Production checks after deploying ticket 042 (expected values)

Migrations `ledger 0014` (choices only) and `importers 0006` (new `importers_bankformat`, the
`bankrow_source_valid` check now also allows `bank`). No row is rewritten.

1. **Before and after** the deploy, the id fingerprint is identical and there is no format yet:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*), md5(string_agg(external_id, ',' ORDER BY id)) FROM importers_pendingbankrow"
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_bankformat"   # 0
   ```
2. Upload one real export of your Italian bank: the wizard opens. Note which fields were guessed;
   expected: all of them (a miss → note the header text and file a vocabulary follow-up).
   If the export ends with a line that has an amount but no date (e.g. "Saldo finale"), the
   preview marks it `not a date in this format` and Save stays off (plan Q2): delete that line in
   a text editor, upload again, and file a follow-up with the line's exact text.
3. In the preview, the summary's money-out total must equal the statement's own
   "Totale uscite"/"Total out" for the period **to the cent**, and the payment count must equal
   the number of money-out lines in the file (count them in a spreadsheet).
4. Save and import: the line reads "<count> new, 0 already imported, …"; then
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*), sum(amount_cents) FROM importers_pendingbankrow WHERE import_batch_id = (SELECT max(id) FROM ledger_importbatch WHERE source = 'bank')"
   ```
   = (the count, the total in cents) from step 3.
5. Upload the same file again → "This file was already uploaded on <today>". Next month, upload
   that month's export → "Read as <name> · change", no wizard, `<n> new` = that month's
   money-out lines; days covered by both exports give no duplicate:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT external_id, count(*) FROM importers_pendingbankrow WHERE source = 'bank' GROUP BY 1 HAVING count(*) > 1"   # 0 rows
   ```
6. Every mapped row has a mapped id:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_pendingbankrow WHERE source = 'bank' AND external_id NOT LIKE 'bk:%' AND external_id NOT LIKE 'bkref:%'"   # 0
   ```

## Production checks after deploying ticket 044 (expected values)

1. `curl -s -o /dev/null -w '%{http_code}' https://$SHARELO_HOST/api/health` → `200`;
   `curl -s "https://$SHARELO_HOST/api/health?db=1"` → `{"ok": true, "db": true}`.
2. A wrong Host still reaches health but nothing else. The `web` image has no `curl`, so use
   Python inside it:
   ```sh
   sudo $COMPOSE exec backend python -c "import urllib.request as u, urllib.error as e
   for p in ('/api/health', '/api/me'):
       r = u.Request('http://127.0.0.1:8000' + p, headers={'Host': 'wrong.example'})
       try: print(p, u.urlopen(r).status)
       except e.HTTPError as x: print(p, x.code)"
   ```
   → `/api/health 200` and `/api/me 400`.
3. `tail -1 /var/log/sharelo/deploy.log` for this release: `deployed <old>→<new>`, no
   `health check failed`, no rollback.
4. On the Tuesday after the first Monday: `sudo $COMPOSE exec backend python manage.py shell -c
   "from accounts.models import NotificationSent as N; print(N.objects.filter(key__startswith='weekly:').count())"`
   equals the number of people with the weekly summary on and at least one device that accepted
   it. On the household today that is **0** (weekly is off by default) unless someone turned it
   on; a person whose every device failed on both days has **no** row.
5. `curl -s https://$SHARELO_HOST/api/me | python3 -c "import json,sys; print(json.load(sys.stdin)['time_zone'])"`
   → `Europe/Rome`.
6. Settings shows **no** "Email is off" banner (`BREVO_API_KEY` is set since 028). Amounts read
   with thousands separators everywhere, e.g. a 1,234.00 rent shows "1,234.00" on Expenses,
   Balances and in a push.

## Production checks after deploying ticket 043 (expected values)

Migration `accounts 0008` (`Profile.email_changed_at`, a new `EmailRequest.kind` choice). No row
is rewritten. Nothing below writes to the real household group.

1. Note the count of members with neither a profile nor a claim stamp, **before** the deploy and
   right after it (this ticket adds none; the delete in step 5 must not change it either):
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM ledger_member WHERE profile_id IS NULL AND guest_claimed_at IS NULL"
   ```
2. Read-only "before" of the household: save `GET /api/groups/<household>/balances/` (every
   member's `cents` in `nets`).
3. Create a throwaway account; with it create a solo group with 2 expenses. As Kamran create a
   disposable shared group "043 check" (EUR), turn its Home link off at once (`link_active` off,
   so it never touches Home figures), and let the throwaway join it by link. Add one €10.00 equal
   expense paid by Kamran there → `balances/`: Kamran +500, throwaway −500.
4. Change the throwaway's email: the link arrives at the new inbox, the old inbox gets the notice;
   opening the link a second time shows "This link has expired or was already used."
5. Delete the throwaway → the confirm lists 1 solo group with 2 expenses and "You stay in 1
   shared group". Afterwards: "043 check" `balances/` still Kamran +500, the former throwaway
   member −500 (sum 0); its join page does not offer the throwaway's name; step 1's count is
   unchanged; the household `balances/` is byte-identical to step 2. Leave "043 check" in place
   (it keeps a guest member; deleting a shared group is out of scope) and rename it
   "043 check (done)".
6. Export from Kamran's account (Account → Download my data):
   ```sh
   jq '.groups | length' sharelo-export-*.json          # = the number of groups on the Groups page
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -tAc "SELECT email FROM auth_user WHERE id <> <kamran's user id>"
   grep -F -c -- "<each email from the line above>" sharelo-export-*.json   # 0 for every one
   ```


## Production checks after deploying ticket 045 (expected values)

Splitwise CSV: the rows someone paid for themselves (every person 0.00). Numbers below are from
`backend/tests/fixtures/splitwise_csv/full_export.csv`, whose
rows are invented. Use a **test group** in EUR.

1. Upload, match both people, leave *Advanced: description markers* off, Preview: "66 new
   expenses, 1 new payment"; the section "3 expenses someone paid for themselves" lists
   `Sam- flight x-y` 41.30, `Alex- pottery` 18.00, `Alex- coffee` 5.40; "3 still to decide";
   Import disabled. No row shows "category not found" (`Food and drink - Other`, `Life - Other`
   and `Entertainment - Other` now map to that parent's Other).
2. Back to Advanced, turn markers on, `Sam-` and `Alex-` at the start: "Markers matched 3 of 3
   personal rows". Preview: each of the three shows "By marker", Sam 1 and Alex 2; balances
   Sam 0.00 / Alex 0.00 ✓ Equal; Import enabled.
3. Import: "Imported 66 expenses, 1 payment and 3 personal expenses; 0 skipped". Balances page:
   nobody owes anything. Expenses: `flight x-y`, `pottery`, `coffee` without the marker, each
   personal.
4. Insights, by member, 2026-02-03 to 2026-05-31 (if this is the main group): Sam 736.75,
   Alex 718.87, total 1,455.62 EUR.
5. Upload the same file again: "0 new rows: nothing new in this file", 70 already imported, no
   personal rows asked for.

Not applicable to the API import (019, `import_splitwise`): Splitwise's API gives every user's
paid and owed share, so an expense someone paid for themselves comes in with its payer.

## Production checks after deploying ticket 046 (expected values)

Kamran, with the real Splitwise key, on the server, after `deploy.log` shows the release.

1. Settings → *Import from Splitwise* → *With your Splitwise API key*: paste the key and choose
   *Fetch my groups*. The number of cards equals the number of groups in the Splitwise app's
   Groups tab, without "Non-group expenses". The household group's card shows the same expense
   count as `check_splitwise --group <id> --into <Home id> --map ...` prints for it.
2. Tick the household group and keep **New Sharelo group** (name and currency pre-filled), then
   Start. Preview: every EUR line is "✓ Equal" (or "✓ Equal after a 1-cent rounding fix"), and
   each Splitwise figure equals that person's balance in the Splitwise app's group page, to the
   cent. Import is enabled.
3. Choose Import and **time it from the click to the result**. Expected: under 60 s; write the
   time here. 100 s or more means Cloudflare will cut it (524): stop and open an issue (the
   import needs a background job). `created_expenses + created_payments` must equal the
   preview's shared + personal expenses + payments. The new group's Balances page shows the same
   figures, and Home → Insights shows the group as a linked trip.
4. Open the page again (paste the key again), tick the same group and choose **Into an existing
   group** with the group from step 3. Preview: "N already imported, skipped" with N = the count
   from step 3, and "Nothing new to import". Import answers "Imported 0 expenses and 0
   payments".
5. The key is nowhere. Use the first 8 characters of the key (`<k8>`):
   `docker compose -f compose.prod.yml -f deploy/compose.server.yml logs web | grep -c '<k8>'`
   → 0; `grep -c '<k8>' /var/log/sharelo/deploy.log` → 0;
   `docker compose ... exec db psql -U sharelo sharelo -c "select count(*) from django_session where session_data like '%<k8>%'"`
   → 0 (sessions are signed base64 rather than plain text, so this is a smoke check; the full
   scan is `tests/test_importers_splitwise_api_import.py`).
6. Paste a wrong key: the message is "Splitwise did not accept this key. Copy it again from
   secure.splitwise.com/apps."
7. (048) After the release that carries 048, paste your real key: the page lists your Splitwise
   groups. If it says "Splitwise refused the request (403)", Splitwise blocked the request
   itself; `docker compose -f compose.prod.yml -f deploy/compose.server.yml logs web | grep
   'splitwise 403'` shows the first 120 characters of Splitwise's answer (never the key). Open
   an issue with that line.

## Production checks after deploying ticket 049 (expected values)

`$COMPOSE` = `docker compose -f compose.prod.yml -f deploy/compose.server.yml`.

1. The migration only labelled rows: `sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import ExchangeRate as E; print(E.objects.exclude(source='ecb').count(), E.objects.count())"`
   → first number **0**, second the total you had before (94477 or more).
2. `sudo $COMPOSE run --rm backend python manage.py fetch_rates --currency VND --since 2026-04-01 --until 2026-05-10`
   → `40 days fetched, 0 still missing`. Run it again → `0 days fetched, 0 still missing`.
3. In a EUR group, add an expense in BGN dated 15 Jan 2026: the sheet shows
   `1 BGN = 0.51129188 EUR`; `/api/groups/<id>/rate/?currency=BGN&date=2026-01-15` shows
   `"source": "fixed"`. With date 2025-12-31 → `"source": "ecb"`.
4. Splitwise API import (Import from Splitwise page) of the VND, THB and PHP groups: the preview
   shows **no** "No exchange rate" message and no `no_rate`; Import succeeds; the balance check
   is OK as in the 046 checks.
5. One VND expense from that group: original amount × its rate equals its amount (the expense
   shows both).
6. Insights for the imported VND trip (linked into Home): opens with figures, no error; the
   preview before the import showed no "Insights for this trip will need rates" line.
7. `sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import ExchangeRate as E; print(E.objects.filter(source='manual').count())"`
   → `0` after your imports (every day came from a source; any other number means a rate was
   typed — compare it with the provider before keeping it).
8. Next morning `sudo $COMPOSE logs cron | grep 'secondary rate fetch failed'` → nothing.

## Production checks after deploying ticket 051 (expected values)

### Splitwise Home group: why the BGN line differs

1. Import from Splitwise → the real Home group (EUR) → Preview (a dry run; nothing is written).
   The BGN line shows **"Splitwise 0.00 BGN · after import −6.20 EUR"** and, under it, "Why it
   differs" with `in_currency_cents = +12.13 BGN` and **"Rates and rounding 0.00 EUR"**.
2. Expected, from plan 051 §3(a): **`unexplained_cents = +12.13 BGN`** ("Not in any BGN expense:
   +12.13 BGN": no BGN-coded row carries it) AND **at least one listed conversion row**
   (EUR-coded, `x_cents` null: "amount in BGN not given by Splitwise"). This deliberately
   replaces the round-1 "expect 0": with one `currency_code` per API row, 0 unexplained is
   possible only if a BGN-coded row the target does not hold carries the 12.13, which §3(a)
   rules out for the real group.
3. Failure = no conversion row listed (the marker `creation_method == "conversion"` is wrong, or
   the conversion is not in the expense list) or `unexplained` ≠ 12.13 BGN: record in
   `docs/REVIEW-LOG.md` each listed row's raw `id`, `currency_code`, `cost`, `creation_method`,
   and the member's `paid_share`/`owed_share`, plus the raw `members[].balance` entries, and open
   a ticket. Only `importers/splitwise/mapper.py:is_conversion` changes if the marker differs.

### The partner: main group from the join prompt (parts 1–2)

1. Before deploying, note Kamran's links:
   `select count(*), array_agg(distinct main_group_id) from ledger_grouplink where profile_id = <kamran>;`
2. After deploy the partner opens Home and sees "Make Home your main group (Home)?" → **Yes**.
3. Expected: the partner's Insights → Home for the current month shows the **same total as Kamran's**
   (shared Home, same "our shares"); `GET /api/me` for the partner has `main_group_id` = Home's id.
4. Expected: Kamran's query from step 1 returns the **same count and `{<Home id>}`** as before —
   The partner's Yes moved nothing of Kamran's.

## Production checks after deploying ticket 056 (expected values)

Run once right after the deploy that applies migration `ledger 0017_group_kind`, before anyone
changes a group's type in Settings.

1. Every main group is `home`, and nothing else is:
   `sudo $COMPOSE run --rm backend python manage.py shell -c "from accounts.models import Profile; from ledger.models import Group; mains = set(Profile.objects.exclude(main_group=None).values_list('main_group_id', flat=True)); homes = set(Group.objects.filter(kind='home').values_list('pk', flat=True)); print(len(mains), len(homes), mains == homes)"`
   Expected: the two counts are equal (Kamran and the partner share Home, so most likely `1 1 True`) and
   the last value is **`True`**.
2. Every other group has the kind its live expense span gives (≤ 60 days inclusive → `trip`, else
   `other`, no expense → `other`):
   `sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import Group; from ledger.services.groups import default_kind; print([g.name for g in Group.objects.all() if g.kind != default_kind(g)])"`
   Expected: **`[]`**. A name in the list means the migration and the service rule differ:
   record the group's first and last live expense dates in `docs/REVIEW-LOG.md` and open a ticket.
3. Kamran's `/groups`: Home first with "Main · Home"; every group with an open balance under
   Active; "Settled · n" collapsed, where n = the groups that are settled and quiet for more than
   60 days. Cross-check n:
   `sudo $COMPOSE run --rm backend python manage.py shell -c "from django.utils import timezone; from accounts.models import Profile; from ledger.services import group_list; p = Profile.objects.get(user__email='<kamran>'); print(sum(r.section == 'settled' for r in group_list.list_rows(p, [], timezone.localdate())))"`
   Expected: the number printed equals the n on the "Settled · n" header.


## Production checks after deploying ticket 058 (expected values)

Run once right after the deploy that applies migration `ledger 0018_household_categories`.

1. Before the deploy, the tree is the seed only:
   `sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import Category; print(Category.objects.count(), Category.objects.filter(is_default=False).count())"`
   Expected: **`50 0`**. A second number above 0 means rows were written outside the seed; the
   migration turns them into defaults (everyone's): note them in `docs/REVIEW-LOG.md`.
2. After the deploy:
   `sudo $COMPOSE run --rm backend python manage.py shell -c "from ledger.models import Category; print(Category.objects.count(), Category.objects.filter(is_default=True, owner=None).count())"`
   Expected: **`50 50`**.
3. As Kamran, `GET /api/categories/`: 7 level-1 nodes and 43 level-2 nodes, every one
   `own: false, archived: false, hidden: false, foreign: false`.
4. Kamran: Settings → Categories → Add a category "Pets", then Add sub-category "Vet". The partner
   opens Settings → Categories and sees **Pets › Vet** marked "yours". If it was only a test,
   Kamran archives it (Archive), and it moves under "Archived and hidden".
5. `/g/<main>/splitwise-import` opens `/import?source=splitwise-csv&group=<main>` with Home
   chosen; `/import/splitwise` opens `/import?source=splitwise-api`.

## Production checks after deploying ticket 060 (expected values)

Migrations `importers 0008–0010`: formats move from groups to people, `PendingBankRow` gains
`direction` and `hints`, `BankUpload` records which format read each batch. No staged row, id or
expense is rewritten. There are no built-in banks any more: Revolut and Wise files need a format
made once in Settings › Bank formats.

0. **Before** the deploy, record (a) the live formats per group, (b) the row fingerprint, (c)
   who uploaded through each format:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_bankformat WHERE deleted_at IS NULL"
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT source, status, count(*), md5(string_agg(external_id, ',' ORDER BY id)) FROM importers_pendingbankrow GROUP BY 1, 2 ORDER BY 1, 2"
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT f.id, f.name, m.profile_id AS creator, count(DISTINCT u.profile_id) AS uploaders FROM importers_bankformat f JOIN ledger_member m ON m.id = f.created_by_id LEFT JOIN importers_pendingbankrow r ON r.external_id LIKE 'bk%:' || f.id || ':%' LEFT JOIN ledger_member u ON u.id = r.uploaded_by_id GROUP BY 1, 2, 3"
   ```
   Expected (c): every format's only uploader is its creator (likely: only Kamran has uploaded).
   A format with another uploader: that person must create their own format after the deploy.
1. **After** the deploy, (b) is identical row for row, and no live format lacks an owner:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_bankformat WHERE owner_id IS NULL AND deleted_at IS NULL"   # 0
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_bankformat WHERE deleted_at IS NULL"   # = (a), minus formats only a guest made and nobody used
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(*) FROM importers_pendingbankrow WHERE direction <> 'out'"   # 0
   ```
2. The number of rows the "Maybe imported before" flag marks, predicted by the same SQL the test
   `test_production_check_sql_counts_the_same_rows_as_the_flag` checks against the code:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT count(DISTINCT r.id) FROM importers_pendingbankrow r JOIN importers_pendingbankrow e ON e.group_id = r.group_id AND e.date = r.date AND e.amount_cents = r.amount_cents AND e.currency = r.currency AND e.import_batch_id < r.import_batch_id AND e.id <> r.id WHERE r.status = 'pending' AND ((r.external_id LIKE 'rv:%' AND e.uploaded_by_id = r.uploaded_by_id AND e.source = r.source) OR ((r.external_id LIKE 'bk:%' OR r.external_id LIKE 'bkin:%' OR r.external_id LIKE 'bkref:%') AND e.direction = r.direction AND NOT (r.external_id LIKE 'bkref:%' AND e.external_id LIKE 'bkref:%' AND regexp_replace(r.external_id, '^bkref:[0-9]+:', '') <> regexp_replace(e.external_id, '^bkref:[0-9]+:', ''))))"
   ```
   = the Possibly added chip minus the rows flagged "added by hand" (040), summed over uploaders.
3. **The Wise export that failed on 2026-12-10.** Settings › Bank formats › Create, name "Wise",
   choose the file. Expected guesses: date "Created on" (`YYYY-MM-DD HH:MM:SS`), amount "Source
   amount (after fees)" with direction "Direction" (OUT = out, IN = in), status "Status" keep
   COMPLETED, bank row id "ID". Put NEUTRAL under Skip; the preview must then be clean. Count in a
   spreadsheet the lines with Status = COMPLETED and Direction = OUT (= N) and their total per
   currency (= T). Save, then in the Home group Import from bank › Wise › the same file: the
   summary says "N new" and the skipped counts per reason add up to (data lines − N); the review
   shows exactly N rows and their total per currency is T to the cent:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT currency, count(*), sum(amount_cents) FROM importers_pendingbankrow WHERE import_batch_id = (SELECT max(batch_id) FROM importers_bankupload) GROUP BY 1"
   ```
   No expense exists for them until "Import" in the review.
4. Upload the same Wise file with one extra empty line at the end → "0 new, N already imported".
5. Revolut: create a format from a recent Revolut export (date "Completed Date", amount "Amount"
   negative = out, **fee "Fee"**, status "State" keep COMPLETED). Pick one line of the export
   with a non-zero Fee (e.g. a card payment abroad): after import and review its expense must be
   |Amount| + Fee to the cent (difference from |Amount| = exactly the Fee; 0 means the Fee role
   is missing from the format). Watch: on a money-in row the fee *reduces* the refund (20.00 in, 0.30 fee → 19.70, 020's
   "Fee − Amount"); if a real refund shows a fee, add that case to the tests (result review round 2):
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT r.raw->>'amount', r.raw->>'fee', r.amount_cents, e.amount_cents FROM importers_pendingbankrow r LEFT JOIN ledger_expense e ON e.id = r.expense_id WHERE r.source = 'bank' AND r.raw->>'fee' NOT IN ('', '0', '0.00') ORDER BY r.id DESC LIMIT 5"
   ``` Uploading a month you imported before 060 shows
   its rows under **Possibly added › Maybe imported before** (new ids, flagged by step 2's rule):
   skip them there.

## Production checks after deploying ticket 061 (expected values)

Migration `importers 0011`: new nullable/defaulted columns on bank rows and uploads, the 040
linked-expense index replaced by one that also exempts parts 2…N of a merged payment. No staged
row, id or expense is rewritten.

1. Settings › Bank formats › the Wise format: map "Target amount (after fees)" → Shop amount,
   "Target currency" → Shop currency, and "Source fee amount" → Fee if not yet; Save → succeeds
   (before: refused with `reference_not_unique` on lines 422, 423 …). The preview counts the
   identical lines (expected 0 for the real export) and the payment groups (expected ≥ 4).
2. Import the export into the trip group. The four ids of the ticket appear as four "Paid from 2
   balances" rows. The VND …9000000011 row shows **480,000.00 VND**, and in a EUR group its
   amount in cents equals
   ```sh
   sudo $COMPOSE exec web python manage.py shell -c "import datetime; from ledger.services import rates; print(1439 + rates.convert(4130000, datetime.date.fromisoformat('<date of line 422>'), 'VND', 'EUR'))"
   ```
   (the stored VND rate of that date; at 30,000 VND/EUR that is 1,577). THB …9000000013 shows
   **4,280.10 THB**, BGN …9000000014 **11.85 BGN** = **6.10 EUR** (256 + 354 cents). After
   Import, each expense's `amount_cents` equals the number shown:
   ```sh
   sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT external_id, amount_cents, original_amount_cents, original_currency FROM ledger_expense WHERE source = 'bank' AND external_id LIKE 'bkref:%CARD_TRANSACTION-9000000011'"
   ```
3. Re-upload the same file (with an earlier "Import from"): `0 new`, every row "already
   imported".

## Production checks after deploying ticket 063 (expected values)

No migration. **Expected change:** Home is now per person (ADR 021). A trip only your partner is in no
longer counts in your Home, search or budgets, and is no longer named. So the two of you can see
different totals, and a different "spent" on the same budget. Nothing is lost: the partner still sees it.

1. Life › Insights › This group › Compare people, one past month: Spent of both people adds up to the
   month's total on the Overview (difference **0.00**), and Paid of both adds up to the same total.
2. The same month, each person: Shared + Personal − Spent = **0.00**.
3. Home, one past month, before and after the deploy, each partner signed in: equal, except for
   groups only the other partner is in, and at most 0.01 per day on which one person has a personal and a
   shared expense in the same category of a foreign trip. Any other difference is a bug.
4. Click three category bars of one person: the list's "…'s share" − the bar = **0.00** each time.

## Production checks after deploying ticket 064 (expected values)

Migration `importers 0012` only adds columns and two tables; no row is rewritten.

1. Right after the deploy, bank review of Life: To review, Done and Skipped show the same three counts as
   before, and Settings › Shop rules has the same number of rules.
2. Edit 3 waiting rows on the computer until it says "Saved", then open the review on the phone:
   **3 of 3** rows show the edits.
3. Skip one shop with "Always skip", then import the next month. With N lines of that shop in the file, the
   result says "**N always skipped**" and To review grows by the new rows minus N. Skipped shows them as
   "Always skipped".
4. In the Revolut format, skip `Tipo` = currency exchange. The preview's count equals the lines with that value:
   `grep -c "Cambio valuta" file.csv` (use the value your file has).
5. Add your name exactly as one real transfer line writes it: that row shows "Transfer between my own
   accounts" with Split = Skip, and a payment to a shop with a longer name does not.

## Production checks after deploying ticket 065 (expected values)

No migration, nothing is stored.

1. Home › Insights › Year, one past year, Trips: spread. Note the total and the first three categories, then
   open "Year in review" for that year: each figure − its Insights figure = **0.00**.
2. The first year of the Splitwise history: a sentence instead of a comparison, and no "Compared with" card.
   The year after it is compared only if the first expense was in January.
3. This year: "so far, until <today>". The change is against the same days of last year, so it is not the
   difference Insights' Year view shows until 31 December.
4. Share with **Only percentages**, once as an image and once as a PDF: **0** amounts in either.
5. The page is complete in under **2 s** at home.

## Production checks after deploying ticket 066 (expected values)

Two migrations: `ledger 0019` (one new, empty table) and `accounts 0009` (one column, on for everybody). No
existing row changes, so **before anybody taps anything** the Subscriptions total in Insights equals its value
from before the deploy.

1. Home › Recurring › "Found in your expenses": write down how many there are and which are wrong. More than
   **2** wrong ones means a tolerance in ADR 023 is too wide; put the names in an issue.
2. Tap **Only track** on one that comes from the bank: "Subscriptions per year" grows by exactly amount × 12
   (× 52 weekly, × 1 yearly), and the number of expenses does not change.
3. After the next bank upload with that payment: **one** expense for it, a later "last" date, the same total.
4. The total on the page − (each active rule × 12 or × 1) − (each tracked line that is neither stopped nor
   "Counted as your recurring rule") = **0.00**. Insights › Home shows our share only, so it is lower in a group
   with a guest.
5. `send_notifications` prints `price pushes sent: 0` on the first morning.

## Production checks after deploying ticket 067 (expected values)

Two migrations: `accounts 0010` (choices only) and `ledger 0020` (one empty column). No existing row changes. Sessions stay;
somebody who opened a share link before the deploy and wants to sign up opens it once more.

| Check | Expected |
|---|---|
| Sign in with Google, on the phone and on the desktop. Then every main page and `/admin/`, with the browser console open | works; no "Content Security Policy" line. **Never tested with the real Google or behind Cloudflare**, which can add scripts of its own (its analytics beacon: turn it off, or it stays blocked) |
| `curl -sI https://$SHARELO_HOST/` | one `content-security-policy` line, starting `default-src 'self'` |
| `curl -s -o /dev/null -w '%{http_code}' https://$SHARELO_HOST/api/docs/` | `404` |
| 21 wrong passwords at `/admin/login/` within an hour, for an address that is **not** yours | the 21st at the latest is 429 |
| Replace the link of a test group and open the old one | "Link not found" |
| In a test group, end the access of a second account that has the group open | its next tap shows "not found"; your balance is as before; the share link has changed |
| `sudo $COMPOSE logs backend` after all this, searched for your address and for `/reset/` | your address: **0** lines; `/reset/`: only as `/reset/[hidden]` |
| Settings → version, Insights Home, bank review | open as before |

If Google sign-in fails with a policy line in the console, the line names the address to add in
`backend/sharelo/headers.py`. Signing in with a password works meanwhile.

## Production checks after deploying ticket 068 (expected values)

One migration, `ledger 0021`: two new columns on the table of job results. Do the first two rows on the day of the deploy, or the next
morning's push says that the check has never run.

| Check | Expected |
|---|---|
| `df -h /var/lib/docker` | at least 2 GB free |
| `sudo $COMPOSE exec cron /app/deploy/backup.sh`, then `sudo $COMPOSE exec cron /app/deploy/verify-backup.sh` | `backup: …` without `no figures`, and both `sharelo-<today>.dump` and `.json`; then a last line `OK: …`. Its number of expenses equals `sudo $COMPOSE exec db psql -U sharelo -tAc "SELECT count(*) FROM ledger_expense WHERE deleted_at IS NULL"` |
| `sudo $COMPOSE exec db psql -U sharelo -l` | **0** databases ending in `_verify` |
| `df -h /var/lib/docker` again | within 0.1 GB of the first time (write-ahead log may stay a little longer) |
| `sudo $COMPOSE exec db psql -U sharelo -c '\du sharelo'` | `Superuser` |
| `https://$SHARELO_HOST/admin/health/` as Kamran | `verify_backup` OK today; alarms go to at least 1 device |
| `sudo $COMPOSE exec cron python manage.py watch_backups` | `0 problems; newest backup …; pushes sent: 0` |
| The next Sunday after 07:30: `tail /var/log/sharelo/verify.log` | a new entry ending in `OK: …` |

## Production checks after deploying ticket 069 (expected values)

No migration; no stored row changes.

| Check | Expected |
|---|---|
| On a real iPhone and a real Android phone: open the group, tap + | the cursor is in "In one line" and the keyboard is up. **Not testable here**: Playwright has no soft keyboard |
| Type `12.50` and a shop you use often | its category and split appear, with "from last time" below the buttons |
| Type `7 days pass 20` | "Which is the amount?" with 7.00 and 20.00; Save is off |
| Save, then Undo within 10 seconds | the expense is gone and the balance is as before. The other person's phone may already have shown the push |
| Android, installed app: hold the icon | "Add expense" is in the menu and opens the form in the group you opened last. It can take a few days, or a new install, to appear |
| iPhone: hold the icon | no such entry; iOS does not support it |

## Production checks after deploying ticket 070 (expected values)

One migration, `ledger 0022`: a new, empty table. The deploy creates a new volume by itself. **Do the first row within a month.**

| Check | Expected |
|---|---|
| Cloudflare → R2 → bucket → Settings → Object lifecycle rules | the rule (30 days then, 90 since ticket 079) has the prefix `sharelo-`. Until then R2 drops receipts after 30 days, and the next night copies them again |
| `sudo docker volume ls`, look for `receipts` | one volume ending in `_receipts` |
| iPhone and Android: add an expense with "Take photo", held sideways | the photo is upright in the expense and full screen; pinching zooms. **Not testable here**: no real camera |
| iPhone: "Choose files" → a photo taken outdoors; download it again from the expense and look at its details in Photos | no map |
| The full address of that photo in a private browser window | `not_found` |
| `sudo $COMPOSE exec cron /app/deploy/backup.sh`, then `sudo $COMPOSE exec cron /app/deploy/verify-backup.sh` | the first ends in `2 receipts, 2 new`, the second in `OK: … 2 receipts, …` |
| After the next deploy: the same photo | still opens |
| `df -h /var/lib/docker` | 1,000 receipts take about 0.75 GB, twice (app and backup). With less than 2 GB free the app refuses new files |
| The next morning: `https://$SHARELO_HOST/admin/health/` | `run_daily` ran today, and no line about files that no expense names |

### Memory with two large photos at once (070, not measured before the release)

Kamran accepted 070 without this number (#111), so it is measured here, once. The app itself sends small JPEGs, about 94 MB in one process.
Only somebody who writes to the API directly can send a large WebP, the heaviest kind, so this check does the same. Use Chrome on a computer.

1. On the server: `sudo docker stats`. Note `MEM USAGE` of the `backend` container, and leave it running.
2. In the app: add an expense called `memory test` in a group. Stay on that group's page and open the browser's console (F12).
3. Paste this. It makes a picture of 16 megapixels and uploads it twice at the same time:
   ```js
   {
     const group = location.pathname.split("/")[2];
     const c = Object.assign(document.createElement("canvas"), { width: 4600, height: 3450 });
     const ctx = c.getContext("2d");
     for (let i = 0; i < 5000; i++) {
       ctx.fillStyle = `hsl(${Math.random() * 360} 80% 50%)`;
       ctx.fillRect(Math.random() * 4600, Math.random() * 3450, 200, 200);
     }
     const photo = await new Promise((done) => c.toBlob(done, "image/webp", 0.8));
     const list = await (await fetch(`/api/groups/${group}/expenses/?q=memory+test`)).json();
     const token = document.cookie.match(/csrftoken=([^;]+)/)[1];
     const send = () => {
       const body = new FormData();
       body.append("file", photo, "photo");
       body.append("upload_id", crypto.randomUUID());
       return fetch(`/api/groups/${group}/expenses/${list.results[0].id}/receipts/`, { method: "POST", headers: { "X-CSRFToken": token }, body });
     };
     console.log(photo.type, photo.size, (await Promise.all([send(), send()])).map((r) => r.status));
   }
   ```
4. Paste it once more: the first time, one worker may have taken both pictures, one after the other. Then delete the expense.

| Check | Expected |
|---|---|
| The console, both times | `image/webp`, a size under 10485760, and `[201, 201]` |
| Highest `MEM USAGE` of `backend` | less than 800 MB above the number before. About 500 MB is an **estimate** from one 50-megapixel picture (831 MB), not a measurement |
| `sudo $COMPOSE logs --since 15m backend`, look for `SIGKILL` | nothing. `Worker … was sent SIGKILL! Perhaps out of memory?` means the server is too small for it |

If it is more, or a worker was killed: open a ticket to lower `MAX_OTHER_PIXELS` in `backend/ledger/services/receipt_images.py`.

**Files that no expense names** come from an upload that was cut off, or from a rollback that restored the database. They are harmless, and
nothing removes them, on purpose (ADR 028). To see them: `sudo $COMPOSE exec cron ls -l /var/lib/sharelo-receipts`.

## Production checks after deploying ticket 071 (expected values)

**Before the deploy**, open Insights → Home → Month and note every budget row of this month and the last two. Also run this and note the two numbers:

```
sudo $COMPOSE exec backend python manage.py shell -c "from ledger.models import Budget as B, BudgetLimit as L; print(B.all_objects.count(), L.objects.count())"
```

| Check | Expected |
|---|---|
| The same three months in Insights after the deploy | every row with the same amounts, to the cent |
| `sudo $COMPOSE exec backend python manage.py shell -c "from ledger.models import Budget as B, BudgetLimit as L; print(B.all_objects.count(), L.objects.count(), B.all_objects.exclude(owner=None).count(), B.all_objects.filter(period='yearly').count(), L.objects.filter(carry_over=True).count())"` | your two numbers, then `0 0 0` |
| Settings → Budgets → Add: a category you used this month, *Only me*, 1.00, *Others can see it* off. On your partner's phone open Settings → Budgets, and Insights with you chosen | not there; "No budgets to show for <you>." unless you share another one |
| The next morning after 08:00 | one push on your phone, "Your budget, … is over budget by …"; none on your partner's. Then delete the budget |
| Settings → Budgets → Add → Groceries → *Suggest a limit* | each month equals the Groceries bar of that month in Insights (trips: spread, Everyone) and the average is their sum / number of months |

**Good to know:** if you import each month's bank file in the following month, a budget that carries over can warn late, or not at all, after an overspent
month. The amounts on the page are right (ADR 029).

## Production checks after deploying ticket 072 (expected values)

| Check | Expected |
|---|---|
| Main group → Expenses → last month → Export → Excel | rows of the sheet Expenses without the header = the number of expenses in the result line; the sum of Amount = its total, to the cent |
| The same with *Include linked trips* | the sum of "Amount in EUR" = the total on the page |
| The whole group, no filter: Export → CSV → Semicolon, *Include payments* on. Open it in your Excel | amounts are numbers, "à" and "è" are right. Sum of "Paid: <you>" − sum of your own column = your figure on Balances, to the cent (positive: you get money back) |
| On the iPhone: Export → Excel | the share sheet opens; "Save to Files" gives a file that opens. If it downloads instead, that is fine too: the phone did not allow sharing after the wait |
| Insights → Home → Compare people → Export table | the sheet People has the same amounts as the cards |

If everything lands in one column in your Excel, export again with the other separator.

## Production checks after deploying ticket 073 (expected values)

The phone gets the new version the second time it opens the app after the deploy. Do the checks with the installed app.

| Check | Expected |
|---|---|
| Open Home once. Flight mode on, close the app completely, open it again | the list is there, "No connection" on top, "As of" with the time you were last online |
| Still in flight mode: add `12.50 test` and `20 gbp test` in Home, both *Split equally*; look at Balances | two rows "Waiting to send"; the **same** balance as before, "2 waiting expenses are not counted here" |
| Flight mode off, app in front | within 30 seconds both rows are gone. The group has exactly **2** more expenses, and your balance moved by exactly your partner's share of 12.50 plus their share of the GBP expense's EUR amount |
| `sudo $COMPOSE exec db psql -U sharelo -c "SELECT count(*), count(DISTINCT external_id) FROM ledger_expense WHERE external_id LIKE 'app:%'"` | two equal numbers |
| Delete both test expenses. In a desktop browser: sign in, open Home, sign out, then developer tools → Application → IndexedDB → `sharelo` | `waiting` and `reads` have 0 rows |

**On the iPhone, use the app from the home screen.** Safari clears websites that were not opened for 7 days, and with them expenses that still wait. The installed app and Safari
do not share their data.

## v0.7.0 could lose an expense typed on a phone (fixed by ticket 087)

**Text for the release notes, and for people who use Sharelo on a phone:**

> Version 0.7.0 could lose an expense on a phone if you closed or reloaded the app within a moment after tapping Save, with or without internet. With two browser tabs open, a change to an expense that was still
> waiting to be sent, or its deletion, could be lost as well. This is fixed. A lost expense cannot be restored. Please compare the expenses you typed on a phone since you got version 0.7.0 (released on
> 28 December 2026) with your bank statement or receipts, and add what is missing.

- Affected: only the phone layout, for the loss at Save. The desktop panel waited for the storing already.
- No query finds a lost expense: it was never on the server, and nothing is left on the device.
- The phone gets the fixed version the second time it opens the app after the deploy. Until then the old one still runs.

## Production checks after deploying ticket 090 (expected values)

No migration.

| Do | Expected |
|---|---|
| `/privacy` and `/terms` before the new settings are in `.env` | your name and `Contact: …`; no line that starts with "Address:" or "Company number:"; "private person" nowhere |
| Put `OPERATOR_ADDRESS` and `OPERATOR_REGISTER` into `.env` (a company), `sudo $COMPOSE up -d backend`, reload | 1 line "Address: …" and 1 line "Company number: …" on each page |
| `/admin/health/` with both empty | no problem about them |
| `/privacy` › "Services outside the EU" | Cloudflare, and Google only if sign-in or notifications are on |
| `correct_name --find` with your own name | your account and one line for each of your groups; nothing changes |

## Production checks after deploying ticket 087 (expected values)

Open the installed app twice first, so that it runs the new version.

| Do | Expected |
|---|---|
| Flight mode on. Add `1.11 test a`, Save, and swipe the app away the moment the form is gone. Open it again. Five times, with 1.11, 1.12, 1.13, 1.14 and 1.15 | **5** rows "Waiting to send" |
| Flight mode off, app in front | within 30 seconds **0** rows; the group has exactly **5** more expenses, together **5.65** |
| Online: `2.22 test b`, Save, swipe away at once, open again | within 30 seconds exactly **1** expense of 2.22 |
| `sudo $COMPOSE exec db psql -U sharelo -c "SELECT count(*), count(DISTINCT external_id) FROM ledger_expense WHERE external_id LIKE 'app:%'"` | two equal numbers |
| Delete the 6 test expenses | the balance is as before |

## Production checks after deploying ticket 078 (expected values)

| Do | Expected |
|---|---|
| Before the deploy, open `/api/groups/<id>/balances/` of the main group and of one trip in the browser and save both; do the same after it, with no change to expenses in between | the files are identical |
| Same two groups, in the answer after the deploy | the `net` values of `members` add up to **0**, and each equals the value under `nets` |
| Groups list | the main group's "my balance" equals your value on its Balances page, to the cent |
| Main group → Balances → Share | each person's figure equals the Balances page; the total equals the sum of the shares |
| Add an expense of 10.00, split equally, and tap Undo while Balances is open in a second window; reload that window several times during it | every reload shows your balance either as before or moved by exactly 5.00; never an error |
| The next backup check (Sunday 07:30, or `verify-backup.sh` by hand) | last line starts with `OK` |

## Production checks after deploying ticket 076 (expected values)

**Before the deploy**, count the rules the next daily job will pause: running, due by tomorrow, and paid by or naming somebody whose access ended. Rules paused by hand are left out, because `rules paused:` does not
count them either.

```sql
WITH ended AS (SELECT id, group_id FROM ledger_member WHERE access_ended_at IS NOT NULL)
SELECT count(*) FROM ledger_recurringrule r
WHERE r.deleted_at IS NULL AND NOT r.paused
  AND r.next_date <= current_date + 1 AND (r.end_date IS NULL OR r.next_date <= r.end_date)
  AND EXISTS (SELECT 1 FROM ended e WHERE e.group_id = r.group_id AND (
        e.id = r.payer_id
     OR (r.split_type = 'percentage' AND r.split_params->'basis_points' ? e.id::text)
     OR (r.split_type = 'exact' AND r.split_params->'cents' ? e.id::text)
     OR (r.split_type = 'shares' AND r.split_params->'shares' ? e.id::text)
     OR (r.split_type = 'full_for_other' AND coalesce(r.split_params->>'other_id', e.id::text) = e.id::text)));
```

| Check | How | Expected |
|---|---|---|
| Rules are paused, none fails | `sudo $COMPOSE logs cron` after the next 06:00 UTC run | `rules paused:` = the number above, `rules failed: 0`. A rule due later is paused on its date |
| The others know | open a group with such a rule | the card "… is paused: … no longer has access" in every tab, gone after Resume, Keep paused or Delete |
| No balance moved | `python manage.py db_figures` before and after the deploy | the same balance for every member, to the cent |
| New splits | a test group of three; end one person's access; add 10.00 split equally | 5.00 and 5.00; the third person's balance unchanged |
| Undo | give the access back, open the share link in a private window, take the name | the old balance; a browser that was open before stays outside |

## Production checks after deploying ticket 075 (expected values)

1. `curl -s https://$SHARELO_HOST/api/me` shows `"email_enabled": true`.
2. Run `sudo $COMPOSE exec db psql -U sharelo -c "SELECT count(*) FROM auth_user"` and note the number.
3. In a private window, create an account with **your own, existing** address, then with a new one. Both pages say "Check your inbox", and both `POST /api/auth/sign-up` answer `200` with `{}`. Brevo's log shows exactly
   **2** new mails: "This address already has a Sharelo account" and "Finish creating your Sharelo account". The count of step 2 is still the same.
4. Open a test group's share link in a private window, create an account with another new address, and open the mail on the phone. After choosing the password, that group's join page appears, signed in. The count is now **1** more, and
   `SELECT email_verified_at IS NOT NULL FROM accounts_profile ORDER BY id DESC LIMIT 1` says `t`.
5. The link is hidden in logs. The server keeps no access log, so an empty search alone would prove nothing. Two checks:

```sh
sudo $COMPOSE exec backend python manage.py shell -c "from sharelo.logs import redact; print(redact('GET /sign-up/abc:1:x')); print(redact('POST /api/auth/sign-up/confirm'))"
# prints: GET /sign-up/[hidden]
#         POST /api/auth/sign-up/confirm

sudo $COMPOSE logs backend | grep -cP '(?<!/auth)/sign-up/(?!\[hidden\])'   # after step 4: 0
```

## Production checks after deploying ticket 079 (expected values)

No migration. First, once: change the lifecycle rule in R2 to **90 days** (prefix `sharelo-`), and add `no_check_bucket = true` to
`/etc/sharelo/rclone.conf`.

| Check | Expected |
|---|---|
| `sudo $COMPOSE exec cron rclone version` | first line `rclone v1.76.1` |
| `sudo $COMPOSE exec cron /app/deploy/backup.sh > /tmp/b 2>&1; tail -n 1 /tmp/b; grep -c ERROR /tmp/b` | `backup: … copied and checked: r2:sharelo-backups …`, then `0`. Before 079 there was a `501` line for every new file. **Not testable here**: tests use a folder as the remote |
| `time sudo $COMPOSE exec cron python manage.py watch_backups` | `0 problems; newest backup …; newest copy off the server taken <today> …; pushes sent: 0`, in a few seconds. It asks R2 only for the list of names and for one file, however many days are there, and gives up after 120 s. Put the measured time into PR #134 |
| `sudo $COMPOSE exec -e BACKUP_REMOTE=r2:does-not-exist cron python manage.py watch_backups` | `1 problems`, `The backups off the server cannot be read`, and **one push** on your phone (none if today's alarm was already sent). Then run the row above again, so the health page is right |
| The compare command in `docs/deploy.md` section 7 | `0 differences found`, and two matching files for every day since R2 was set up, at most 28 |

## Production checks after deploying ticket 080 (expected values)

No migration, nothing stored.

| Check | Expected |
|---|---|
| Insights › Home, this month, Look ahead | "Spent so far" = the number at the top of the page. Spent + Known + Everyday = the middle of the range, to the cent |
| The same card, "Known, still to come" | every active rule and tracked payment with a date left this month, once; none that is already in the expense list |
| The day after a rule's date | it left Known and is in Spent; the middle changed only by the everyday part (one day less) |
| "Usual month" | the middle one of the last three month totals in Insights |
| "Without one-off purchases" | the large purchases you remember. A regular bill in this list means it is not tracked: track it on the Recurring page |
| Recurring › Next 30 days, "waiting in your bank review" | only on the phone of the person who uploaded the file |
| Time of `/api/home/analytics/look-ahead/` in the browser's network tab | under 1 second |
| "On track for" | nowhere, also not in the year view |

## Production checks after deploying ticket 081 (expected values)

Migration `ledger 0025`: three empty columns and one empty table; no row is changed.

| Check | Expected |
|---|---|
| `python manage.py db_figures` before and after the deploy | the same expenses, sums and balances. The only new table is `ledger_tripbudget` with 0 rows; `django_migrations` has one more |
| `SELECT count(*) FROM ledger_expense WHERE per_day IS NOT NULL` and `SELECT count(*) FROM ledger_group WHERE trip_start IS NOT NULL`, right after the deploy | 0 and 0 |
| Any trip group, Expenses | looks as before, no trip card. Settings has a new "Trip" card with "No dates set" |
| Set dates and a budget on a trip | Paid in advance + Daily spending so far + Dated later = Total = the group's total in Insights over the whole trip, to the cent |
| The figure by hand | (budget − paid in advance − daily spending before today − dated later) ÷ days left, rounded down, minus today = "You can still spend …" |
| "Paid in advance", opened | your flights and hotels. An Airbnb filed under another category is missing here: open it and choose "Count per day: No" |
| Set "Budget for me" without sharing it, then look on the partner's phone | no sign of it |

## Production checks after deploying ticket 082 (expected values)

No migration. On a real trip that is over:

| Check | Expected |
|---|---|
| Trip summary › See in Insights, on the desktop | the same total; difference 0.00 |
| On the summary | Paid in advance + On the spot = the total, and the people add up to it |
| By hand: total ÷ (people × days) | "per person per day", to the cent, and the same figure in Compare trips |
| Groups list | a finished trip with every balance at 0.00 is under Settled, with an open balance under Active. No group of another type changed its section |
| Old trips without dates, also those from Splitwise | show "Trip finished" once on each device, until dismissed |
| Share › Save as image, with both choices left as they are | no amount, and no name but your own. Read the title: a name of somebody outside the group can only be in there |

## Production checks after deploying ticket 083 (expected values)

One migration (`accounts 0012`), one new package (`segno`, in the image).

| Check | Expected |
|---|---|
| Account › My payment details: enter your PayPal.Me name. On your partner's phone, who owes you: Balances › Pay › Open PayPal | PayPal shows **your** name and the exact amount. This is the real confirmation of the link format (ADR 038). If not, remove the name and report it |
| The same with a Revolut and a Wise name | the name shown, and the name pasted after Copy, is exactly the one you stored |
| Scan the QR code with a banking app, do not send | holder, IBAN, the amount to the cent and "Sharelo: <group>" are filled in |
| Balances before and after opening PayPal | the same; difference 0.00, no new row in History |
| Yes on two devices of the payer | one new row in History, the debt is 0.00 |
| Change one detail | one mail, without the IBAN in it. With a wrong password nothing changes and no mail comes |
| Remind twice | one notification, then "was already reminded on …" with the date of the next one |

## Production checks after deploying ticket 084 (expected values)

Two migrations (`accounts 0013`, `ledger 0026`); both only add columns and one table. **Before the deploy** write down N:
`sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT count(*) FROM accounts_profile"`.

| Check | Expected |
|---|---|
| `https://<host>/admin/accounts/` | "N accounts", "N without limits", "0 near a limit" |
| `/admin/health/` before `OPERATOR_NAME`, `OPERATOR_CONTACT` and `HOSTING` are in `.env`, and after | 3 lines "… is empty", then none |
| The morning after, `sudo $COMPOSE logs cron \| grep accounts` | `accounts reminded: 0, deleted: 0` |
| Both partners add an expense and a receipt; balances before and after the deploy | works as before; difference 0.00 |
| A test account through a share link, `LIMIT_EXPENSES_PER_DAY=2` in `.env`, three expenses; then take the line out | 2 in the group, 1 waiting with the reason; after opening it and Save: 3 |
| Block the test account while it is open on a phone, then unblock | the next page is the sign-in page; your group and balances are unchanged; after unblocking it signs in again |
| Close sign-up on the page, `/login` in a private window | no "Create account"; after opening a share link there it is back. Open sign-up again |
| `/privacy` | your name, contact and host; "14 days on the server, and 90 days in a second place". **Compare 90 with the rule in R2 by eye**: the app sees only the files |
| 15 days after a deploy: `ls -l /var/backups/sharelo/predeploy.*` | no such file |

## Production checks after deploying ticket 085 (expected values)

| Check | Expected |
|---|---|
| `/` in a private window | the landing page; "Create account" only if sign-up is open |
| `/` signed in, and the installed app on both phones | your groups, no landing page |
| "Try the demo" 15 minutes after the deploy, timed twice | under 2 seconds each; the second opens the same demo |
| `sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'demo\\_%'"` with one demo open | 2: the demo and the day's data |
| "Size of the data" on `/admin/accounts/` before and after the deploy | about 15–20 MB less: Postgres' own tables no longer count |
| All numbers on `/admin/accounts/` before and with a demo open | the same |
| The next morning: `sudo $COMPOSE exec cron sh -c "pg_restore --list /var/backups/sharelo/sharelo-<day>.dump \| grep -c demo_"` | 0 |
| The count of schemas 24 hours and 10 minutes after the demo started | 1 |
| The address in a messenger | title, sentence and picture |
| `curl -sI https://<host>/login \| grep -i x-robots`, then `/` | `noindex`, then nothing |

## Merges wait for `gate` (ticket 086, once)

CI writes a commit status `gate` on every pull request. GitHub refuses a merge without it only after these clicks (issue #132), after 086 is merged:

1. GitHub → Settings → Rules → Rulesets → `protect-develop` → "Require status checks to pass" → Add checks → `gate`. Leave "Require branches to be
   up to date before merging" **off**. Save.
2. The same in `protect-main`.

| Check | How | Expected |
|---|---|---|
| The rule is there | `gh api repos/Kamran-ov/sharelo/rules/branches/develop --jq '.[].type'`, then with `main` | `required_status_checks` in both lists |
| A ticket PR cannot be merged early | on a PR with the label `plan-review`: `gh pr view <n> --json mergeStateStatus` | `BLOCKED`, the merge button refuses, and `gate` says "waits for the label result-review" |
| A reviewed one can | the same PR with `result-review` and all jobs green | `gate` is green, `CLEAN` |
| A merge costs one job | Actions → the `develop` run after a merge | `detect` ran, at most `docs` too; the other jobs are skipped |

`gate` stays pending although all jobs are green: the label or the head changed while they ran. Take `result-review` off and put it on again.

## Production checks after deploying ticket 091 (expected values)

No migration, and no stored row changes.

| Check | Expected |
|---|---|
| New group, type left alone | "Other" (or "Home" while "Make this my main group" is ticked), no trip fields; the group is as before |
| New group, type Trip, ten days from today, "Budget for everyone" 1000, "Budget for me" 432.10 | the card says "You can still spend 43.21 … today" for me and 100.00 for everyone, before anybody joined |
| The same with the last day before the first | "The trip ends before it starts." under the last day, and no new group in the list |
| Open that trip on your partner's phone after they joined | the 1,000.00, no sign of the 432.10 |

## Production checks after deploying ticket 093 (expected values)

Two migrations: `ledger 0027` adds one column, `pantry 0001` three empty tables.

| Check | Expected |
|---|---|
| Balances and number of expenses before and after the deploy | the same |
| `sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT (SELECT count(*) FROM pantry_shoppingitem), (SELECT count(*) FROM pantry_shoppingchange), (SELECT count(*) FROM ledger_group WHERE pantry_on)"` right after | 0, 0, 0 |
| Any group on both phones | no "Shopping" tab; the only new thing is "Pantry & meals" in the group settings |
| Switch it on in Home, add `milk 2 l` on one phone | the other phone shows "Milk 2 l" under Dairy & eggs within 10 seconds |
| `500 g flour`, then `1 kg flour` | one line, 1.5 kg |
| One phone in flight mode: tick 3, add 1, close the app, open it, flight mode off | the other phone shows exactly these 4; `pantry_shoppingchange` has grown by 4 |
| Finish shopping → "Finish and add the expense" | the add form with Groceries; no expense before Save |

## Production checks after deploying ticket 094 (expected values)

One migration, `pantry 0002`: a new empty table, and `pantry_productsection` is renamed to `pantry_product`. **Before a rollback** open the app online once on each phone: a "Finish shopping" that still waits there would lose its pantry part (ADR 042, "Known limits").

| Check | Expected |
|---|---|
| Balances and number of expenses before and after the deploy | the same |
| `sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT (SELECT count(*) FROM pantry_pantryitem), (SELECT count(*) FROM pantry_product), (SELECT count(*) FROM pantry_shoppingitem)"` right after | 0, then the number that `pantry_productsection` had before, then the same number of list rows as before |
| Tick 3 products on the list, one of them washing powder, and finish | 2 packs under "At home" on both phones within 10 seconds |
| Both phones in flight mode: finish the same basket on each, flight mode off | every product once |
| Milk: tick "Always have it", then "Used up" | one "Milk" on the list, on both phones |
| A pack without a date | the line says "Estimate: about …", never "Best before" |

## Production checks after deploying ticket 095 (expected values)

Three migrations: `accounts 0014`, `ai 0001`, `pantry 0003`. One new package, `anthropic`. Without a key nothing changes for anybody. Setting it up: "Reading receipts with Claude" above.

| Check | Expected |
|---|---|
| Balances and number of expenses before and after the deploy | the same |
| `sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT (SELECT count(*) FROM ai_aicall), (SELECT count(*) FROM pantry_receiptreading)"` without a key | 0, 0 |
| `/privacy` and the pantry page without a key | no word of Anthropic, no button for a receipt |
| `/admin/accounts/` after entering the key | "AI this month (UTC): $0.0000 of $5, 0 calls" |
| Switch AI on for your own account only | you have "Choose a photo" (on a wide screen "Read a receipt") on "At home"; the other account has not |
| Read one real receipt | the lines are those on the paper; **1 call**, and a cost above $0.0005 and below $0.02 |
| Read a receipt with 40 lines or more | every line down to the last one before the total, not "could not be read"; **2 calls**, this one also below $0.02 |
| The first photo again | the same lines, still 2 calls |
| Press "Add" on both phones | the products are in the pantry once |
| The next day, in the Console: cost of this workspace and day | the same as on the page to $0.0001. If not, empty the key and open an issue |
| `sudo $COMPOSE logs backend \| grep -c sk-ant` | 0 |

## Production checks after deploying ticket 096 (expected values)

One migration, `pantry 0004`: four new tables, nothing else changes. Without a key there is no button. Before you switch anybody on, decide about the food rules (issue #159, "Reading receipts with Claude" above).

| Check | Expected |
|---|---|
| `sudo $COMPOSE exec db psql -U sharelo -d sharelo -tc "SELECT (SELECT count(*) FROM pantry_meal), (SELECT count(*) FROM pantry_pantryitem), (SELECT count(*) FROM pantry_shoppingitem)"` before (without the first) and after | 0, and the same two numbers as before |
| The next receipt, or the first question for meals | the new consent, once per person |
| **10 real products** in the pantry, one with a typed date of tomorrow and one with an amount. Ask: dinner, 2 people, 30 min, only what we have | 1 or 2 calls more on `/admin/accounts/`, **each between $0.01 and $0.09**. Every "At home" product is really there. The product of tomorrow is in the first idea, or fits none of them |
| One of the ten under "Never use", then ask again | it is in no title, ingredient or step |
| The page on the other phone | the same ideas, **no new call** |
| "We cooked this" on both phones, for a meal with the product that has an amount | that product is lower **once**, by exactly the amount on the screen |
| Plan a meal that uses it | "Kept for your plan" names it |
| The query below | no `timeout` and no `max_tokens`; `tokens_per_s` is **80 or more** |
| The next day, in the Console: cost of this workspace and day | the same as on the page to $0.0001 |

```sh
sudo $COMPOSE exec db psql -U sharelo -d sharelo -c "SELECT outcome, tokens_out, round(extract(epoch FROM finished_at - created_at), 1) AS seconds, round(tokens_out / extract(epoch FROM finished_at - created_at)) AS tokens_per_s FROM ai_aicall WHERE purpose = 'meals' ORDER BY id"
```

An answer may have 6,000 tokens and 75 seconds, so below 80 tokens a second a long one meets the time-out, and a lost call counts with about $0.09. Then lower `MAX_TOKENS` in `backend/pantry/services/meals_asking.py` to 75 times what you measured, if that is still well above the largest `tokens_out`. Otherwise set
`AI_MODEL_MEALS=claude-haiku-5-5` and ask the same again.
