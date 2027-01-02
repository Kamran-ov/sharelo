# Testing

Ticket 034. Three layers, each as fast as the machine allows, so every new feature pays the
least test time. All targets finish on their own (no watch modes) and print `make <target>: N s`.

| Command | What runs | Where |
|---|---|---|
| `make test` | lint + pytest + vitest, all three at once (`make -j3 --output-sync=target`) | CI and locally |
| `make e2e` | build + Playwright, every worker | **locally only** |
| `make test-all` | `make test`, then `make e2e` | locally |
| `make test-changed` | pytest `--testmon` + `vitest run --changed` | locally, quick loop |
| `make e2e-one T=<file.spec.ts or title grep>` | one spec (no rebuild unless `frontend/dist` is missing) | locally |
| `make test-backend` / `make test-frontend` | one layer (`PYTEST_ARGS=` / `VITEST_ARGS=` narrow it; `PART=1/2` = one part of the backend tests) | both |
| `make test-times-backend` / `make test-times-frontend` | after a run with `TIMES=1`: total, 10 slowest, red when one test took over 30 s | CI |
| `make test-frontend-one T=<file> [G=<title grep>]` | one vitest file; **exits 1 when 0 tests ran** | locally |
| `make lint-backend` / `make lint-frontend` | one half of `make lint` | both |
| `make test-docs` | only the `reads_docs` tests | CI docs job |
| `make selftest` | proves every check can fail (planted errors in a temp copy) | CI selftest job, locally |

GitHub CI runs the same targets split over parallel jobs (see "CI jobs" below, ticket 037). It
does **not** run Playwright (decision of 2026-11-29). That moves a
guard from CI to the process: the REPORT of every ticket that touches `frontend/` or an API the
frontend reads must contain the local `make e2e` summary line (CLAUDE.md Definition of Done,
`tickets/README.md`).

On a laptop with Docker put `USE_DOCKER=1` before `make`. `docker compose up -d db backend frontend` starts the development servers (always with
`-d`). After a change of `frontend/package.json` run `docker compose build frontend`. PostgreSQL is 17 in compose and CI and 16 in cloud
sessions; both work. To run `pytest` without `make`, set `DATABASE_URL` and `SECRET_KEY`.

Without Docker, `make build-frontend` builds the web app into `backend/frontend_dist`; Django then serves it at the site root.

## On your phone, through a tunnel

With the app of README "Run it on your laptop" running: `cloudflared tunnel --url http://localhost:8000` prints an https address. Then change `.env`:

| Mode | `.env` | Open |
|---|---|---|
| laptop | `HTTPS=0`, `ALLOWED_HOSTS=localhost,127.0.0.1` | `http://localhost:8000` |
| tunnel | `HTTPS=1`, `ALLOWED_HOSTS=<host>.trycloudflare.com`, `CSRF_TRUSTED_ORIGINS=https://<host>.trycloudflare.com` | the address the tunnel prints |

and run `docker compose -f compose.prod.yml up -d` again. With `HTTPS=1` the app sends http to https, so `localhost:8000` stops working until
you change back. Without `BREVO_API_KEY` every email is printed to `docker compose -f compose.prod.yml logs backend`.

## What each layer covers

- **pytest (`backend/tests/`)** — services (money, splits, balances, rates, analytics), every
  API route (status, permission matrix, payload), management commands, deploy scripts with
  stubbed `docker`/`curl`, settings guards. Postgres only. This is where business rules are
  proved.
- **vitest (`frontend/src/**/*.test.ts`, `frontend/guard/`)** — pure frontend logic in `lib/`
  (money formatting, presets, recurrence previews, filters, summary text) and guard tests
  (no colour/font literals, router future flags). jsdom, `TZ=Europe/Rome`.
- **Playwright (`frontend/e2e/`)** — user journeys through the real backend and the built
  SPA: sign-in, expenses, balances, recurring, bank import, insights, PWA. Chromium only:
  `phone` (390×844), `served` (Django serving the SPA), `desktop` (`desktop*.spec.ts`: the
  1280×800 smoke and, since 052, the desktop shell at 1440×900; since 053
  `desktop-tables.spec.ts`, whose 200-row bank file is generated in the spec by
  `revolutCsv(200)` — distinct days and amounts so no row is flagged — and never committed),
  `isolation` (the parallel-safety KEY test). Details: `docs/e2e.md`.

## How to add a test

- **Backend:** a `test_<property>` function in the closest `backend/tests/test_*.py`, named
  for the property, not the function. Use the fixtures in `tests/conftest.py` (`world`,
  `api_a`, `group`, `members`, …). Pair every refusal with a passing case. A new route under
  `/api/` fails `test_route_table_covers_every_group_url` or
  `test_route_table_covers_every_non_group_url` until it is added to the matching permission
  table in `test_api_access.py` with its statuses (anonymous, guest session, signed-in).
  It must also get a row in `tests/test_api_bad_params.py:PARAM_ROUTES` (ticket 038) with
  the query parameters it reads and one valid request: the sweep then sends blank, garbage
  and partial values to each parameter and bad ids to each path id, and fails on any status
  other than 200/400/404. A parameter the view reads (recorded during the valid request) or
  that drf-spectacular declares but the row does not list fails the table.
- **A write in the middle of a read (078):** `tests/interleave.py`. `sweep(read, prepare)` repeats a read once per statement it
  makes, and each time a second connection commits a write right after that statement. Assert that no step `is_mixed`: the answer
  is the one before the write or the one after it. The helper fails when no write ran, when it used the reader's connection, or when it
  changes nothing. Needs committed data (`transaction=True`). Use it for figures that must agree with each other.
- **Update routes (039):** a new PATCH or PUT route fails
  `test_partial_update_census.py::test_census_covers_every_update_route` until it has a `CENSUS`
  entry; a new POST fails until it is in `CENSUS` or in `NOT_UPDATES` with a one-line reason.
  An entry names its request serializer, how to snapshot the object (every stored column),
  how to read it back through its GET, and one row per writable field: the value to send
  alone, the fields derived from it, or the refusal code plus a companion body that succeeds.
  `test_census_lists_every_writable_field` fails on a serializer field with no row (and a row
  naming no writable field). The census then checks that each field alone changes only itself
  and its derived fields, that every refusal writes nothing, that the response equals the GET
  row, and that the response matches the declared schema (recursively). A new hand-built GET
  body belongs in the `shapes` fixture, with data that makes each of its lists non-empty.
- **Frontend load states (038):** a page that fetches renders through `<QueryState>`
  (`components/ui.tsx`). `guard/load-states.test.ts` fails any empty check (`length === 0`,
  `!x.length`, `length < 1`, `total === 0`) in a query page that is not inside `empty=` or
  guarded by `isError`/`isSuccess`; exempt a line only with `// load-state: <reason>`.
- **Guards that read the source (044):** `backend/tests/test_bug_class_guards.py` (parsed with
  `tests/source_scan.py`, non-test backend code) fails on: any `.get_or_create(`/
  `.update_or_create(` whose receiver is not exactly `<Model>.<plain manager>` (a chained
  queryset, a related manager or a soft-delete manager like `Budget.objects` hides rows from the
  upsert; allow a safe one in `ALLOWED_UPSERTS` with a reason); a `Category` row written outside
  `*/migrations/`; a module reading `paid_cents`/`owed_cents` that is not in
  `ALLOWED_MONEY_READERS` (every "net" goes through `balances.py`); a date-range lookup
  (`__date`, `__lte`, `__range`, `Trunc*`, …) on a `DateTimeField` that is not in
  `ALLOWED_DATETIME_RANGES`. Frontend: `guard/dates.test.ts` bans `toISOString(` in `src/`
  (dates come from `lib/dates.ts`), `guard/money.test.ts` allows the ungrouped `centsToInput`
  only where it fills an input (`useState(`, `initial=`, `value=`, `amountText:` or a
  `// money-input: <reason>` comment); every shown amount uses `formatMoney` ("12,345.67").
- **Seeds (044):** the category tree is seeded only by `ledger/migrations/0002`, which runs once
  per database and uses `get_or_create`, so editing it never reaches an existing database. A
  seed change is a **new** data migration that uses `update_or_create`; e2e fixtures are plain
  creates after a TRUNCATE (rows that survive the wipe, like `ExchangeRate`, use
  `update_or_create`), so a changed fixture reaches an old e2e database on the next reset.
- **Calendar matrix (044):** a module that reads "today" through the code carries
  `pytest.mark.calendar_matrix`; `tests/conftest.py` then runs each of its tests at seven frozen
  days (`CALENDAR_DAYS`: 1 Jan, 28 Feb, leap day 2028-02-29, 1 Mar, 31 Mar, 31 Dec and a Sunday),
  each at 12:00 Rome with `TIME_ZONE=Europe/Rome` and the clock stopped (`time-machine`,
  `tick=False`), so a test that hard-codes the real calendar fails on at least one of them and
  none can cross midnight by running slowly. A test about crossing midnight moves the clock
  itself (`traveller.move_to`, `test_weekly_pass_across_sunday_midnight`). time-machine does not
  freeze Postgres: a marked module must not compare `Now()`/`CURRENT_DATE` with a date. Outside
  the matrix, tests run with `TIME_ZONE=UTC` (`settings_test`). Use `calendar_today` (the
  frozen date) in a marked test instead of reading the clock again.
- **Frontend unit:** `src/lib/<module>.test.ts` next to the module. Keep logic in `lib/` so it
  is testable without a browser. `findBy…` and `waitFor` wait up to 5 s, and a test may take 20 s;
  both limits are in `src/setupTests.ts` (077), so do not give a single wait a shorter one.
- **e2e:** `frontend/e2e/<area>.spec.ts`; import `test`/`expect` from `./fixtures` (never from
  `@playwright/test`), start with `test.beforeEach(() => resetFixture())`, assert only data
  your own test created or the fixture seeds. Never hard-code a port: use `baseURL`
  (relative paths) or `backendPort(worker())`.

**A new API route (067)** needs a row in `tests/test_api_access.py`: the status for a guest and for a member (`ROUTES`), or for
signed out, guest and signed in (`NON_GROUP_ROUTES`). Outsiders and former members are then tested by themselves. A new
body or query field that names a row needs one in `tests/test_api_foreign_ids.py`. The failing test names what is missing.

## Parallel databases

- **pytest:** `pytest -n auto` (pytest-xdist); pytest-django gives worker `gwN` its own
  database `test_sharelo_gwN`, created fresh every run (`PYTEST_DB=--create-db`, locally and
  in CI). `--reuse-db` is not the default: a worker whose last test was `transaction=True`
  leaves its database flushed (the seeded categories are gone) and the next run fails, and
  measured it saved nothing (38 s fresh vs 41 s reused on 4 cores).
- **`serial` marker:** a test that cannot share the machine with other workers gets
  `@pytest.mark.serial` with the reason on the line above. `make test-backend` runs
  `-m "not serial"` in parallel (`--dist worksteal`), then `-m serial` alone (exit 5, "none collected", counts as
  success). Fix order dependence at the root first; `serial` is the last resort. Marked today: tests with threads that
  race on purpose. A test that migrates its database back and forth needs no mark, each worker has its own.
- **Order (089):** `worksteal` gives a worker that is done tests of another one, so an ordinary test may follow a
  `transaction=True` one, which leaves the database empty. `tests/conftest.py` brings the seeded rows back first. A test must
  never count on what ran before it.
- **Autovacuum is off in the test databases (089)**, set per table by `django_db_setup`. A test's rows are never committed,
  so it found empty tables and told the planner so; then a small `SUM` took half a minute, at random. Nothing changes on the
  server. A test about a query plan calls `ANALYZE` itself.
- **e2e:** worker `N` gets database `sharelo_w<N>_e2e`, backend port `81NN`, preview port
  `41NN`, mail directory `frontend/.e2e-mail/wN/`. `make e2e` runs
  `e2e_prepare --workers $E2E_WORKERS` first: migrate `sharelo_e2e` once, then clone it per
  worker with `CREATE DATABASE … TEMPLATE`. `resetFixture()` calls `e2e_reset --worker N`.
  The `_e2e` guard refuses every other name.

## Data shared by the tests of a file (ticket 089)

A table test with a hundred rows built the same households a hundred times. `tests/shared_world.py` builds them once:

```python
@shared
def _start():                      # or: w = shared(InsightsWorld)
    world = World()
    return world, make_rome_ids(world)
```

- Each test gets a deep copy of what was returned, runs in a savepoint and has its own receipts folder. Nothing it changes is seen by the next.
- One set of data is open at a time. A test that asks for other data, or for none, does not see it. A test takes at most one `shared` fixture.
- A test may close the connection. The data is then given up when that test ends, not when the next one begins: the next one may use no database, and would find the dead connection.
- With `calendar_matrix` it is built once per frozen day.
- Not for `transaction=True`: the run says so and fails.
- Use it when many tests of one file start from the same data. For a few tests a plain fixture is simpler.

## Parts and slow tests (ticket 089)

- **Parts:** CI runs the backend tests as `PART=1/2` and `PART=2/2` on two machines. `tests/parts.py` gives whole files to the parts by the
  seconds in `tests/part_seconds.json`. A new file needs nothing, it counts as a usual one. Without `PART` everything runs.
- **Renew the seconds** when the two jobs drift more than a minute apart. The artifacts `coverage-1` and `coverage-2` of a CI run hold the
  reports, for one day: `gh run download <run-id> -p 'coverage-*' -D /tmp/ci`, then
  `cd /tmp/ci && python3 <repo>/scripts/test_times.py --write-parts --serial coverage-1/times-serial.xml --serial coverage-2/times-serial.xml coverage-*/times-parallel.xml`
- **Slow tests:** the summary of each CI run shows the number of tests, the total and the 10 slowest, with set-up apart. **One test may take 30 s,
  set-up included; above that the job fails and names it.** What to do: look at what it repeats, share its data, or split it into
  tests that say one thing each. Do not raise the limit, and do not raise `timeout-minutes`: a part should stay under 8 minutes.
- **Compare only the same processor.** GitHub gives different ones, and an AMD EPYC 7763 takes 1.6 times as long as an Intel Xeon 6975P-C.
  Each backend job prints its processor.

## Coverage

`COVERAGE=1 make test` (CI does this): pytest-cov over both pytest passes (`--cov-append` on
the serial pass, so `serial` tests count) followed by `coverage report --skip-covered
--sort=cover` (least covered first), and `vitest run --coverage` (v8). No threshold yet. Python 3.12 counts the lines itself
(`core = "sysmon"` in `pyproject.toml`), which costs almost nothing; the old tracer cost a sixth of the time.

On a pull request `decide` writes one figure for both backend parts to the summary (`scripts/coverage_total.py`), or
`coverage: not combined (<reason>)`. A missing part is that reason, never a smaller figure. It does not touch the gate.

## Troubleshooting

- **Trying `PYTEST_DB=--reuse-db`:** it keeps an already-migrated schema and whatever the last
  test left behind. Errors such as `Category matching query does not exist` or duplicate
  `django_content_type` keys mean a stale database; a red proof that edits a migration needs a
  fresh one (lesson from 032). Go back to the default `--create-db`.
- **A `transaction=True` test:** give it `serialized_rollback=True` like the others, or do not
  use it; a transactional flush without serialized rollback breaks the `serialized_rollback`
  tests that run after it on the same worker.
- **Port in use (`81NN`/`41NN`):** a previous Playwright run was killed; stop its
  `runserver`/`vite preview` processes.
- **Chromium not found:** set `CHROMIUM_PATH` to a local Chromium (the cloud image has one
  under `/opt/pw-browsers/`). The symptom in the cloud image is `browserType.launch:
  Executable doesn't exist at /opt/pw-browsers/chromium_headless_shell-1194/…`: the image
  ships a newer headless shell than the pinned Playwright expects, so run
  `CHROMIUM_PATH=/opt/pw-browsers/chromium make e2e` (ticket 038: 104 passed that way).
- **Something disappears around a full-page picture:** `page.screenshot({ fullPage: true })` sometimes makes the
  window 1 px wide for about 30 ms, so the app swaps to the phone layout and back and mounts the page again (088).
  Open panels stay; what is only on the page (marked rows, scroll position) does not. Change the window's width in a
  spec with `drawnAt` from `helpers.ts`, which waits until the page has drawn.
- **Fewer cores / debugging one spec:** `E2E_WORKERS=1 make e2e-one T=…`. The `isolation`
  spec skips itself with one worker.
- **vitest and time zones:** the threads pool cannot change a thread's time zone, so the npm
  scripts set `TZ=Europe/Rome`, and a file that switches `process.env.TZ` mid-test runs in a
  process of its own: add it to `OWN_ZONE` in `vite.config.ts` (the project `own-zone`, 074).
- **A test shows the desktop layout and should show the phone:** jsdom has a window 1024 px wide.
  `setupTests.ts` removes its `matchMedia`, so no width means the phone (074); `setWidth` in
  `src/desktop/testing.ts` sets one.

## Concurrent runs (ticket 037)

Two `make test` runs on one Postgres (builder and reviewer routines, a cloud session, the
laptop) share `test_sharelo` and `test_sharelo_gw<N>`; with `--create-db` the second run drops
the first run's databases and the first sees random reds. So `backend/conftest.py`
`pytest_sessionstart` (controller only; xdist workers skip it) opens a raw psycopg connection to
the `postgres` database and refuses to start, exit 4, when `pg_stat_activity` shows any session
on `test_<db>` or `test_<db>_gw<N>` (`sharelo/run_guard.py`):

```
Another pytest run is using its databases: test_sharelo held by 1 session(s):
  pid 13440 on test_sharelo — user sharelo, application other-make-test, client 127.0.0.1, since …
Starting now would drop or reset them under the other run and turn its tests red. Wait for it to
finish (or stop it), or set SHARELO_ALLOW_CONCURRENT_TESTS=1 if you know these sessions are stale.
```

It fails closed: if Postgres cannot be reached the run is refused too ("run guard could not
reach Postgres"). `e2e_prepare` (the first step of `make e2e` / `make e2e-one`, before
Playwright starts any server) runs the same check on `sharelo_e2e` and `sharelo_w<N>_e2e`, so
a second `make e2e` stops instead of `DROP … WITH (FORCE)`-ing the first run's databases.
`SHARELO_ALLOW_CONCURRENT_TESTS=1` skips both checks. Two runs that must overlap use different
names: `TEST_DATABASE_NAME=test_other make test-backend` (what `make selftest` does).

## Test settings (ticket 037)

`sharelo/settings_test.py` removes `BREVO_API_KEY`, `EMAIL_FROM`, `VAPID_*`, `HC_*_URL` and
`GOOGLE_CLIENT_ID` from the environment **before** importing `settings.py` (which derives the
email backend, `PUSH_ENABLED` and its boot refusals from them at import), so a developer's shell
or a compose `env_file` can never switch on Brevo, push or healthchecks inside tests. Removed,
not set to `""`: subprocesses inherit the environment, and `docker compose config` lets an empty
shell variable override the `.env` file a test wrote. A test that needs a value sets it
explicitly (`override_settings`, or the subprocess `env`). `CONN_MAX_AGE = 0` is set inside
`DATABASES["default"]`.

## Cloud session setup

`scripts/cloud-setup.sh` starts Postgres and installs the server's rclone (ticket 079). The backup tests need that
program, as they need `pg_dump`: without it, or with another version, `test_backup_remote.py` fails and names
`deploy/install-rclone.sh`; it never skips. CI installs it in the backend jobs. In the cloud image, `make install` then fails twice
on Debian's system Python, a property of the image and not of the pins (a clean
`python3.12 -m venv` installs them with `--no-deps` and `pip check` is clean):

- `http-ece` (pulled in by `pywebpush`) fails to build with `AttributeError: install_layout`
  from Debian's patched setuptools: set `SETUPTOOLS_USE_DISTUTILS=stdlib`;
- `Cannot uninstall cryptography … installed by debian`: add `--ignore-installed cryptography`.

```
SETUPTOOLS_USE_DISTUTILS=stdlib python3 -m pip install -q --ignore-installed cryptography -r backend/requirements-dev.txt
cd frontend && npm ci
```

Alternative that sidesteps both (used for ticket 038): a venv with a fresh setuptools, then
point the Makefile at it. Put the venv's `bin` first on `PATH` so `shellcheck` (from
`shellcheck-py`) is found by `test_deploy_scripts.py`:

```
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install -q -U pip setuptools wheel
make install-backend PYTHON=/tmp/venv/bin/python
PATH=/tmp/venv/bin:$PATH make test PYTHON=/tmp/venv/bin/python
```

The image's default `python3` is 3.11; CI runs 3.12. Treat a local green as provisional until
CI's backend jobs are green on the same head.

## Updating a dependency (ticket 037)

Backend requirements are exact pins only, direct dependencies first and every transitive one
under `# transitive` (`tests/test_requirements.py` refuses `>=`, `~=`, bare names, URLs, `-e`).
CI installs with `pip install --no-deps` and then `pip check`, so a transitive package missing
from the pins fails CI instead of resolving quietly. Freeze with **Python 3.12**, the version of
the `Dockerfile` and CI:

```
python3.12 -m venv /tmp/pins && /tmp/pins/bin/pip install -r backend/requirements.txt   # after editing the direct pin
/tmp/pins/bin/pip freeze      # -> the runtime file's transitive section
/tmp/pins/bin/pip install -r backend/requirements-dev.txt && /tmp/pins/bin/pip freeze   # -> dev extras
```

Keep packages that are in `requirements.txt` out of `requirements-dev.txt` (it includes the
runtime file with `-r`). The frontend is pinned by `frontend/package-lock.json`; every install
is `npm ci` (Makefile, both Dockerfiles, CI), never `npm install`, also tested.

**Node (074):** the frontend tests need **Node 22.22.2 or newer** (24: 24.15.0 or newer), because of jsdom 31. npm only warns
about an older one. Two places name it, and a test compares both with what jsdom asks for: `node-version` in `ci.yml` and
`frontend/Dockerfile` (`USE_DOCKER=1 make test` runs vitest in it). The root `Dockerfile` only builds the app, so any Node 22 does.

**Build and test tools of the frontend (074):**

- vitest and `@vitest/coverage-v8` always have the same version. When npm refuses a new major version (`ERESOLVE`), take the old ones
  out first: `npm uninstall --package-lock-only vitest @vitest/coverage-v8 jsdom`, then add the new ones.
- Vite builds what is shipped. After an update, compare `frontend/dist` before and after: the size, the list in `sw.js`, the name of
  `workbox-*.js` and the manifest. Run all of `make e2e`.
- Run `npm audit`. Its findings of 2026-12-30 are in `tests/test_requirements.py` (`FINDINGS`), so an old version cannot come back.
- **Three moderate findings stay** (`ACCEPTED` there): `workbox-build` 7.4.1, the newest, with the `glob` 11 it asks for and that one's
  `minimatch`. They are about a cancelled search and about patterns from strangers. Here `glob` lists the files of our own build with
  the patterns in `vite.config.ts`, and nothing of it is shipped. An override to `glob` 15 clears them; it gave the same 18 files in
  the service worker in another order, and 074 had decided to keep it only if the worker stays the same. `workbox-build` 7.3.0 would
  clear them too, but ships older code. When a newer `workbox-build` is out, update it and empty `ACCEPTED`.

## Single-file vitest (ticket 037)

`vitest run <file> -t "<no match>"` exits 0 and looks green. Use
`make test-frontend-one T=src/lib/budgets.test.ts [G="title grep"]`
(`frontend/scripts/vitest-one.mjs`): it fails with "vitest ran 0 tests" when no test passed or
failed (skipped tests do not count). pytest needs no wrapper: 0 collected exits 5.

## Proving checks can fail (ticket 037)

`make selftest` (`scripts/selftest-checks.sh`) copies the tree to a temp directory and, on the
copy only, first runs every target once on the clean copy (must be green), then plants one error
per check, each with a unique `SELFTEST_SENTINEL_*`: a type error (`make lint`), a failing vitest
(`make test-frontend-one`, `make test-frontend`), a filter that matches nothing
(`make test-frontend-one G=`), a failing pytest (`make test-backend`), a test that sleeps too long (`make test-times-backend`), an unused import
(`make lint-backend`) and a `>=` requirement (`tests/test_requirements.py`). Each step checks
the exit code, the sentinel and the runner's own failure count, so a red for another reason
fails the self-test. It prints one `selftest: <step> ok` line per step (about 2 minutes).

## CI jobs (tickets 037, 086)

| Job | Runs when | What |
|---|---|---|
| `detect` | every event that can change the answer | `scripts/ci_paths.py detect`: which jobs this event needs, minus those that already passed on the same code; sets `gate` to pending |
| `backend-1`, `backend-2` | code changed | `make install-backend PIP_FLAGS=--no-deps`, `make lint-backend`, `make test-backend PART=1/2` or `2/2` (coverage), `make test-times-backend`. The same steps in both; if one fails, only that one runs again (089) |
| `frontend` | code changed | `make install-frontend`, `make lint-frontend`, `make test-frontend` (coverage), `make test-times-frontend`, `make frontend-build` (also checks that the offline start is complete: `scripts/check-shell.mjs`, 073) |
| `docs` | only docs changed, or the code passed with other docs | `make test-docs` (`pytest -m reads_docs`) |
| `selftest` | Makefile, `scripts/`, workflows, test settings/plugins, requirements, `package*.json`, `tsconfig*`, `vite.config.ts`; every release | `make selftest` |
| `server` | `Dockerfile*`, `deploy/`, `compose*.yml`, requirements, `package*.json`, `vite.config.ts`, workflows, `scripts/cron-smoke.sh`, `scripts/move-rehearsal.sh`, `scripts/move_rehearsal_app.py`; every release | Builds and starts our images on x86, `move-in` on Arm (until 089 a job `images` built both once more). One job since 086, both parts build the same images. First `make cron-smoke` (ticket 047): builds `backend` + `cron` and starts `db backend cron` with the server compose pair (project `sharelo-cron-smoke`), host dirs `/var/backups/sharelo` and `/etc/sharelo` created root-owned mode 700 as `deploy/bootstrap.sh` does; after 150 s asserts (a) the cron container is `running` with RestartCount `0`, (b) its log has `read crontab: /etc/crontab` and no `level=fatal`, (c) `backup.sh` inside it prints and writes today's dump, readable by `pg_restore --list`, (d) `verify-backup.sh` restores it and says `OK:` (068). Refuses (exit 2) without `CI=true`; never run it on a laptop or the server. Then `scripts/move-rehearsal.sh` (ticket 068): a whole server move with real containers. The `out` half, here on x86, fills an app and runs `deploy/move-out.sh`; the package goes as an artifact (invented data) to `move-in` on **another machine, Arm**, which runs `deploy/move-in.sh` and signs in through the API; groups, sums and balances must be the same. Not covered: `--go-live`, there is no tunnel in CI. Refuses without `CI=true` |
| `move-in` | with `server` | the `in` half, see `server` |
| `decide` | on a PR, after the others | `scripts/ci_paths.py gate`: writes the commit status `gate`; before it, one coverage figure for both parts |

**When (086, ADR 034):**

- **A ticket PR** runs only `detect` until it has the label `result-review`. This holds for every branch `claude/…`, and for any branch
  that changes more than docs. A PR with only docs from another branch (`tickets/…`) runs `docs` without a label.
- **A release** (PR into `main`, push to `main`) needs every job, whatever changed; only docs changed: `docs`.
- **The same code is not tested twice.** Two fingerprints (SHA-256 over mode, blob and path of `git ls-tree -r`), one without the docs paths and one
  with them, are the names of two artifacts, kept 14 days. A job is left out only when GitHub says that the job of that name succeeded in a run of this
  workflow, in this repository, with the same fingerprint. In any doubt it runs. A run started by hand never leaves anything out.
- **The commit status `gate`** is what a merge waits for: `pending` without the label, while checks run and after a cancelled run; `failure` when a needed
  job did not end in `success` (a skipped one too); `success` only after the PR was read again and still has the same head and the label.
- To see why a job did or did not run, open the `detect` job: it prints what is needed and what is left.

A push to a ticket branch cancels that branch's previous run (`concurrency`); `develop` and `main` always finish.

**Docs-only** = every changed path is a root `*.md` (`README.md`, `CLAUDE.md`), under `docs/`
except `docs/design/` (the frontend design guard, `make icons` and `test_emails.py` read it), or
under `tickets/`. A `.md` anywhere else is code. On such a PR only tests marked `reads_docs` run.

**The `reads_docs` audit** (`sharelo/pytest_docs_audit.py`, loaded by `backend/conftest.py`):
an audit hook records every `open` of a docs-only path in the pytest process (same rule:
`ci_paths.is_docs_path`). An open inside a test fails that test unless it is marked; an open in
a module/session fixture needs the fixture's module marked
(`pytestmark = pytest.mark.reads_docs`); an open outside any test (module import, a conftest, a
plugin) is traced on the stack to its test module, which must be marked; a conftest or an
unattributed open always fails. Its cost is within noise (42.4 s vs 43.0 s, 41.4 s vs 41.7 s).
Limits: opens in a subprocess a test starts are not seen, and the frontend is not audited at run
time; instead `test_docs_audit.py::test_frontend_never_references_a_docs_only_path` scans
`frontend/src`, `guard`, `scripts` and the configs for any reference to a docs-only path.

## Command guard (ticket 086)

`scripts/bash_guard.py` is a Claude Code hook (`.claude/settings.json`, `PreToolUse` for `Bash`). It rejects commands that a cloud session's
permission check would refuse without a word, and says what to do instead:

- writing a file of the repository from the shell (`>`, `tee`, inline Python or Node): use the Write or Edit tool;
- `&`, `nohup`, `watch`, `tail -f`, `sh -c`: run it in the foreground, one command;
- loops and `sleep`; dev servers; followed logs; a force-push, a push to `main` or `develop`, `git merge`; `sudo`; `rm -rf` on a top folder.

After such a sentence, carry on: it is not a refusal. The hook never approves anything, the allow and deny rules still apply, and when it cannot
read a command the normal check decides. `/tmp`, heredocs for `gh`, `git commit -F -` or `psql`, `make` and generators pass.
**A new deny rule needs its sentence** in the script and an example in `tests/test_bash_guard.py`, or `test_every_deny_rule_has_a_sentence` fails.

Try one: `echo '{"tool_input": {"command": "make test &"}}' | python3 scripts/bash_guard.py`

## vitest pool (ticket 037)

Measured, not assumed (tabloto found threads slower). Full `npx vitest run`, `TZ=Europe/Rome`,
wall seconds, 3 runs each, with the vitest 2 of that time:

| Machine | `--pool=threads` | `--pool=forks` (default) | Kept |
|---|---|---|---|
| builder cloud session, 4 cores, 2026-11-29 | 9.5, 9.4, 10.2 (median 9.5) | 9.2, 9.6, 9.9 (median 9.6) | threads (a tie; no change) |
| laptop | — | — | not measured yet |

To fill the laptop row: `cd frontend && time TZ=Europe/Rome npx vitest run --pool=threads`, then
`--pool=forks`, three times each.

