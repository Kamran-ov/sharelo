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
| `make test-backend` / `make test-frontend` | one layer | both |

GitHub CI runs `make test` with `PYTEST_DB=--create-db COVERAGE=1` (job `test`) and builds the
images (job `images`). It does **not** run Playwright (decision of 2026-11-29). That moves a
guard from CI to the process: the REPORT of every ticket that touches `frontend/` or an API the
frontend reads must contain the local `make e2e` summary line (CLAUDE.md Definition of Done,
`tickets/README.md`).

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
  `phone` (390×844), `served` (Django serving the SPA), `desktop` (1280×800 smoke),
  `isolation` (the parallel-safety KEY test). Details: `docs/e2e.md`.

## How to add a test

- **Backend:** a `test_<property>` function in the closest `backend/tests/test_*.py`, named
  for the property, not the function. Use the fixtures in `tests/conftest.py` (`world`,
  `api_a`, `group`, `members`, …). Pair every refusal with a passing case. A new route under
  `/api/` fails `test_route_table_covers_every_group_url` or
  `test_route_table_covers_every_non_group_url` until it is added to the matching permission
  table in `test_api_access.py` with its statuses (anonymous, guest session, signed-in).
- **Frontend unit:** `src/lib/<module>.test.ts` next to the module. Keep logic in `lib/` so it
  is testable without a browser.
- **e2e:** `frontend/e2e/<area>.spec.ts`; import `test`/`expect` from `./fixtures` (never from
  `@playwright/test`), start with `test.beforeEach(() => resetFixture())`, assert only data
  your own test created or the fixture seeds. Never hard-code a port: use `baseURL`
  (relative paths) or `backendPort(worker())`.

## Parallel databases

- **pytest:** `pytest -n auto` (pytest-xdist); pytest-django gives worker `gwN` its own
  database `test_sharelo_gwN`, created fresh every run (`PYTEST_DB=--create-db`, locally and
  in CI). `--reuse-db` is not the default: a worker whose last test was `transaction=True`
  leaves its database flushed (the seeded categories are gone) and the next run fails, and
  measured it saved nothing (38 s fresh vs 41 s reused on 4 cores).
- **`serial` marker:** a test that cannot share the machine with other workers gets
  `@pytest.mark.serial` with the reason on the line above. `make test-backend` runs
  `-m "not serial"` in parallel, then `-m serial` alone (exit 5, "none collected", counts as
  success). Fix order dependence at the root first; `serial` is the last resort. Today no
  test is marked.
- **e2e:** worker `N` gets database `sharelo_w<N>_e2e`, backend port `81NN`, preview port
  `41NN`, mail directory `frontend/.e2e-mail/wN/`. `make e2e` runs
  `e2e_prepare --workers $E2E_WORKERS` first: migrate `sharelo_e2e` once, then clone it per
  worker with `CREATE DATABASE … TEMPLATE`. `resetFixture()` calls `e2e_reset --worker N`.
  The `_e2e` guard refuses every other name.

## Coverage

`COVERAGE=1 make test` (CI does this): pytest-cov over both pytest passes (`--cov-append` on
the serial pass, so `serial` tests count) followed by `coverage report --skip-covered
--sort=cover` (least covered first), and `vitest run --coverage` (v8). No threshold yet.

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
  under `/opt/pw-browsers/`).
- **Fewer cores / debugging one spec:** `E2E_WORKERS=1 make e2e-one T=…`. The `isolation`
  spec skips itself with one worker.
- **vitest and time zones:** the threads pool cannot change a thread's time zone, so the npm
  scripts set `TZ=Europe/Rome`, and a file that switches `process.env.TZ` mid-test runs in a
  fork (`poolMatchGlobs` in `vite.config.ts`).
