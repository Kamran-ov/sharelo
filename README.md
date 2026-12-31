# sharelo

See `docs/PLAN.md` and `tickets/README.md`.

## Setup (plain Postgres, e.g. a cloud session without Docker)

```
scripts/cloud-setup.sh   # run it, do not source it; starts PostgreSQL, creates role/db
make install
make test
make lint
```

The Makefile defaults `DATABASE_URL` to `postgres://sharelo:sharelo@localhost:5432/sharelo` and
`SECRET_KEY` to a test value, so nothing needs exporting. Running `pytest` directly (not via
`make`) needs `DATABASE_URL` and `SECRET_KEY` set: `settings.py` defaults to the compose host
`db:5432` and refuses to boot without a `SECRET_KEY`.

## Laptop with Docker

```
USE_DOCKER=1 make test
USE_DOCKER=1 make lint
docker compose up -d db backend frontend   # dev servers; always with -d
```

The backend container mounts the whole repo at `/repo` (working dir `/repo/backend`), because tests read `compose.prod.yml`, `deploy/`, `scripts/` and `frontend/src/api/schema.json`. After changing `frontend/package.json`, run `docker compose build frontend` so the `node_modules` volume is seeded with current deps.

PostgreSQL is 17 in compose and CI, and the distro's 16 in cloud sessions; both are supported.

## Daily job

```
cd backend && python manage.py run_daily            # today = local date (timezone.localdate())
cd backend && python manage.py run_daily --today 2026-10-18
```

Step 1 refreshes ECB rates (a network failure is logged and does not stop step 2). Step 2 creates
every recurring expense that is due, catching up missed days; running it twice creates nothing
new. It prints rates upserted, expenses created and rules failed, and exits non-zero only when a
rule failed. Example cron line (scheduling it on a server is the release step):

```
15 6 * * * cd /srv/sharelo/backend && python manage.py run_daily >> /var/log/sharelo-daily.log 2>&1
```

## Import from Splitwise

**From the app with your Splitwise API key (exact, recommended; 046).** *Import* (desktop
sidebar under Home, the groups list's *Menu*, or Settings; 058) → *Splitwise, with your API key*. Get the key at secure.splitwise.com/apps (register an
application and copy its API key). Paste it, choose *Fetch my groups*, tick the groups and pick a
target for each (a new Sharelo group, linked to your Home, or an existing group). Then go through
each group in turn: match the people, check the preview, and import. Import is enabled only when
the balances after the import equal Splitwise's own balances for that group. The key is used for
those requests only and never stored (`docs/adr/013-splitwise-key-per-request.md`). Re-importing
a group creates nothing new. API: `docs/api.md` "Splitwise API import".

**People who already have an account (050).** In *Match people* (both the API and the CSV
route) a Splitwise person can be matched to a Sharelo account you already share a group with,
listed as "Bea (account · Home)": the import adds that person with their own account, so the
group is in their list at once and they never claim a name. Every import remembers your
matches; the next group opens with them pre-selected and marked "remembered from an earlier
import". Change a choice to overwrite it.

**From the app (CSV export).**
1. In Splitwise, open the group and choose Settings → *Export as spreadsheet*.
2. In this app, open *Import* → *Splitwise CSV file* and pick the group (058; the link is also
   on an empty group's expense list, which opens it with that group chosen). Upload the CSV.
3. Match each Splitwise person to a member, or choose *Add as new person*. Exact name matches
   are pre-selected.
4. Check the preview. Import is enabled only when every person's balance after the import
   equals the file's "Total balance" row.

Uploading a newer export later adds only the new rows. Rows edited or deleted in Splitwise after
an import are listed and must be deleted here first.

Expenses someone paid for themselves are exported with every person at 0.00, so the CSV does not
say who paid them (045). The preview lists them under "N expenses someone paid for themselves":
choose a person per row, *Assign all* to one person, or *Skip these rows*; Import stays disabled
until each one is decided. A chosen row becomes that person's `personal` expense (no effect on
balances, full effect on their spending). If you marked such rows in the description ("Kami-
coffee", "Coffee (K)"), turn on *Advanced: description markers*, type each person's marker and
where it sits, and those rows are assigned automatically and stored without the marker. Nothing
is assumed while the step is off. The API import below has no such gap: Splitwise's API keeps
who paid every row. Details: `docs/api.md` "Splitwise CSV import" and
`docs/adr/006-splitwise-csv-row-ids.md`.

**From the server shell (scripted, for power users).** A one-off import of a Splitwise group's history (`backend/importers/splitwise/`). Every expense
comes in with its real paid and owed shares, payments become settlements, and categories map one
to one. Re-running it creates nothing new.

**The first real run fixes every choice for good.** Re-runs skip rows by Splitwise id, and
nothing is ever hard-deleted, so the only undo is restoring a database dump. Take one first, and
import into a **new, empty** group:

```
pg_dump "$DATABASE_URL" > before-splitwise.sql
```

1. API key: on splitwise.com go to *Your account → Your apps*, register an app, and copy its
   **API key** (a personal key; no OAuth needed). Then `export SPLITWISE_API_KEY=...`. Only this
   command reads it; the app does not need it to boot.
2. Rates: if any expense is not in the group's currency, fetch the ECB history first:
   `python manage.py fetch_rates --since <date of the oldest Splitwise expense>`. Currencies the
   ECB never publishes (e.g. ARS) are listed as `no_rate`, and the import refuses to run.
3. Find the ids: the Splitwise group id is in the group's URL (`/groups/<id>`). Run once
   without `--map` and the command lists every Splitwise user to map, with our group's members.
4. Dry run (writes nothing), then read the printout: counts, errors, unknown categories, cent
   adjustments, and dates shifted by Europe/Rome:

```
cd backend
python manage.py import_splitwise --group 555 --into 7 --map 101=21 --map 102=22 --dry-run
python manage.py import_splitwise --group 555 --into 7 --map 101=21 --map 102=22
```

The real run prints a balance check. The group-currency line must have no ✗. Lines marked
`= after cent adjustment` are Splitwise rounding gaps (e.g. 1000.00 / 3) that we closed with our
one-cent rule. Foreign currencies are shown but not compared, because we convert at ECB rates.
A refusal of any kind (unmapped users, rows that cannot be imported, rows already in another of
our groups) writes nothing and exits non-zero.

5. Check (read-only; any time later too): the same `--group`/`--into`/`--map` with
   `check_splitwise`. It compares the count of expenses and payments, each member's balance, the
   total per year and the total per category with Splitwise, prints OK / DIFF per line (`--json`
   for one JSON object) and exits 1 on any DIFF. `docs/ops.md` says what a clean run prints and
   what to do with a DIFF.

```
python manage.py check_splitwise --group 555 --into 7 --map 101=21 --map 102=22
```

Tested against recorded, anonymised fixtures and stubs only. The real API shapes (`balance[]`,
the `date` format, paging, users who left the group) and Bearer auth against the real host are
first exercised by your first `--dry-run`.

## Import a bank file

Revolut (app → Accounts → Statement → **Excel/CSV**, personal account) and Wise (Statements →
**CSV**) exports become pending rows for the review list. Uploading the same month again, or
overlapping months, is safe: rows already staged are skipped by id. Staged rows are never
deleted, so **always dry-run a new bank's export first** and compare the totals with the file:

```
cd backend
python manage.py stage_bank_file --group 7 --member 21 --dry-run ~/Downloads/revolut.csv
python manage.py stage_bank_file --group 7 --member 21 ~/Downloads/revolut.csv
```

The dry run prints rows seen / ignored / would create / would skip, a total per currency (Revolut:
`Fee − Amount` over completed money-out rows; Wise: `−Amount` over negative rows) and the row
types, and writes nothing. The API is `POST /api/groups/<id>/bank-imports/` (see `docs/api.md`).

**Not yet checked against a real export.** The parsers are tested against hand-written fixtures
only; the column names come from the banks' current exports and may differ. In the app, any
other file opens the bank-format wizard (below); the command line refuses it with
`unknown_bank_format` until a format for that bank exists.

In the app: Expenses → **Import bank file** → choose the CSV. Each new row then needs one tap:
**Shared**, **Personal** or **Skip**, with the category (and its split) already guessed. Tick
"Remember for this shop" to make a shop rule, so next month's rows come pre-filled; rules are
listed, edited and deleted in Settings → Shop rules. Undo works per row while the page is open.

### Any other bank (ticket 042)

A CSV from a bank the app does not know opens a short wizard instead of an error: name the bank,
check the guessed columns (date and its format, one signed amount column or money out / money in
columns, decimal and thousands separators, 1–3 description columns, optional shop, reference and
currency), and look at the preview. **Save** stays off until every line of the file reads. After
that, every file from the same bank (same column names, any order) is read automatically and the
upload line says "Read as <bank> · change". If the bank renames a column, the upload names it
and offers **Edit format**. Formats are listed, renamed, edited and deleted in Settings → Bank
formats. Dry-run works the same once a format exists (`stage_bank_file --dry-run`).

## Your account

Groups → **Account** (or group Settings → Account): change your email (a 1-hour link goes to the
new address; the old one gets a notice), change your password (other devices are signed out),
**Download my data** (a JSON file of your groups and the rows that involve you) and **Delete my
account** (groups shared with others keep every balance; your one-person groups are deleted with
their data after the confirm lists them). API: `docs/api.md` "Account"; decisions:
`docs/adr/012-account-deletion.md`.

## Run it for real on your laptop

One origin, gunicorn, and the daily job on a clock; needs Docker (`compose.prod.yml`).

```
cp .env.example .env
# edit .env: set SECRET_KEY (generator line inside)
docker compose -f compose.prod.yml up -d --build
docker compose -f compose.prod.yml logs backend    # migrations ran, gunicorn listening
# open http://localhost:8000: the landing page, with a demo that needs no account
```

Phone test through a Cloudflare tunnel: `cloudflared tunnel --url http://localhost:8000`, then switch modes.

| Mode | `.env` | Open |
|---|---|---|
| local | `HTTPS=0`, `ALLOWED_HOSTS=localhost,127.0.0.1` | `http://localhost:8000` |
| tunnel | `HTTPS=1`, `ALLOWED_HOSTS=<host>.trycloudflare.com`, `CSRF_TRUSTED_ORIGINS=https://<host>.trycloudflare.com` | the https URL the tunnel prints |

Switch by editing `.env`, then `docker compose -f compose.prod.yml up -d` (recreates `backend` with the new
environment). With `HTTPS=1` the app redirects plain http to https, so `localhost:8000` stops working until you
switch back. The `cron` service runs `python manage.py run_daily` at 06:00 UTC (08:00 Rome).

Email (password reset, verification): without `BREVO_API_KEY` in `.env` every email is printed to
`docker compose -f compose.prod.yml logs backend`; to really send, see `docs/ops.md` "Email (Brevo)".

Without Docker: `make build-frontend` builds the SPA into `backend/frontend_dist` and collects static files;
Django then serves it at the site root.

## Put it on a server

One Ubuntu server behind a Cloudflare Tunnel (no open ports except SSH), nightly backups copied
off the server, automatic deploys when `main` changes: follow [`docs/deploy.md`](docs/deploy.md)
step by step. Scripts live in `deploy/` (`bootstrap.sh`, `update.sh`, `autodeploy.sh`,
`backup.sh`, `restore.sh`, `registration.sh`); the decisions are in `docs/adr/003-server-deploy.md`
and `docs/adr/004-rollback-restores-db.md`. Day-to-day admin (accounts, opening sign-up, alerts
by email and Telegram, Splitwise import on the server, Google sign-in): [`docs/ops.md`](docs/ops.md).
