---
id: 037
title: Test safety and CI speed — run guard, pinned deps, checks that can fail, lean CI
status: in-review
risk: normal
depends_on: [034]
pr: 51
---

## Goal
Test runs never collide, every check can actually fail, packages resolve the same everywhere,
and CI spends minutes only where a change can matter. Source: `docs/tabloto-review.md`
section 4 and bug classes 28–30.

## Scope
- Concurrent-run guard: `backend/conftest.py` `pytest_sessionstart` (controller only, skip on
  xdist workers) opens a raw psycopg connection and refuses to start when `pg_stat_activity`
  shows sessions on `test_<db>` or `test_<db>_gw<N>`. Clear message naming the other run.
  Escape hatch `SHARELO_ALLOW_CONCURRENT_TESTS=1`. The same guard for e2e databases.
- Test settings pin every external service off regardless of `.env`: `BREVO_API_KEY=""`,
  `VAPID_*` unset, `HC_*_URL=""`, `GOOGLE_CLIENT_ID=""` (tests that need one set it
  explicitly). `CONN_MAX_AGE=0` set inside `DATABASES["default"]`.
- Exact-pinned requirements (`==`) for backend runtime and dev, plus a test that refuses any
  range specifier; `package-lock.json` already pins the frontend (assert `npm ci` is used
  everywhere).
- Checks that can fail: a CI-only self-test job (or pytest test using subprocess) that plants a
  type error, a failing vitest and a failing pytest in a temp copy and asserts `make lint`,
  `make test-frontend`, `make test-backend` exit non-zero. A wrapper for single-file vitest runs
  fails when 0 tests ran.
- Measure, don't assume: compare vitest default pool vs threads on the builder session and the
  laptop; keep the faster one (034 assumed threads) and record numbers in `docs/testing.md`.
- CI:
  - `concurrency: cancel-in-progress` on all branches except `develop`/`main`.
  - Separate parallel jobs `backend` and `frontend`.
  - pip and npm caches (`setup-python cache: pip`, `setup-node cache: npm`).
  - Docs-only path: a `detect` job; when every changed path is `docs/**`, `tickets/**`,
    `*.md` (except files read by tests), heavy jobs are skipped and a light job runs only the
    tests marked `reads_docs`. Add the `reads_docs` marker to tests that read repo files
    (ops runbook checks, token-file identity, deploy script tests) and an audit test that fails
    when a test opens a repo doc without the marker.
  - The multi-arch `images` job runs only when `Dockerfile*`, `deploy/**`, `compose*.yml`,
    requirements or `package*.json` change, and always on `main`.

## Out of scope
- Changing what the tests assert; e2e in CI (stays local per 034).

## Acceptance
- Starting `make test` while another run holds the test DB exits with the guard message (KEY:
  guard test with a held connection; and a pair showing it does NOT trigger on xdist workers).
- Requirements test fails on a planted `>=`.
- Self-test proves each of lint, backend and frontend targets exits non-zero on a planted error.
- A docs-only PR (e.g. a plan in `docs/specs/`) finishes CI in under 2 minutes; a code PR still
  runs everything. Measured run ids in the REPORT.
- CI minutes per typical ticket (plan PR + build PR) before/after in the REPORT.
