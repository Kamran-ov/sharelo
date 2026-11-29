---
id: 034
title: Fast, complete test suite — parallel pytest, vitest, Playwright e2e run locally
status: in-review
risk: normal
depends_on: [033]
pr: 47
---

## Goal
Every layer has proper tests and they run as fast as possible, so each new feature costs the
least time: backend (pytest) and frontend unit (vitest) in parallel, browser e2e (Playwright)
run locally (laptop or the builder's session), not in GitHub CI. One command runs everything;
another runs only what a change touches.

## Scope
- Backend: `pytest-xdist` (`-n auto`) with one Postgres test database per worker
  (pytest-django handles `test_<name>_gw<N>`), `--reuse-db` locally, `--create-db` in CI.
  Tests that cannot run in parallel are marked `serial` and run in a second, single-worker
  pass. Fix any test that depends on order or shared state (list them in the REPORT).
- Frontend unit: vitest with the threads pool, `--changed` support for local runs.
- e2e: Playwright `fullyParallel: true`, `workers` = half the CPU cores (configurable via
  `E2E_WORKERS`). Each worker gets its own database `sharelo_e2e_<worker>` and its own backend
  port, prepared and reset by `e2e_prepare` / `e2e_reset --worker N` (extend 011's commands;
  the `_e2e` name guard stays). Chromium only; a 390×844 phone project plus one 1280×800
  desktop smoke project.
- Remove the `e2e` job from GitHub Actions. CI runs lint, pytest (parallel) and vitest only.
  The builder routine's REPORT must include the local `make e2e` summary line (update
  `CLAUDE.md` WORKFLOW and `tickets/README.md` UI-ticket section accordingly).
- Makefile targets (all terminate on their own, no watch modes):
  - `make test` = lint + pytest + vitest (parallel where possible)
  - `make e2e` = build + Playwright (all workers)
  - `make test-all` = both
  - `make test-changed` = pytest `--testmon` (or `--lf`) + `vitest --changed` for quick loops
  - `make e2e-one T=<file or grep>` = one spec
  Each prints its wall-clock time at the end.
- Coverage: `pytest --cov` and `vitest --coverage` report in CI (no hard threshold yet); the
  REPORT lists the 5 least-covered modules.
- Gaps: add tests where 000–033 left obvious holes (list them first in the plan; e.g. the
  token guard, share text, merchant_key edge cases, permission matrix for every new route
  since 010).
- `docs/testing.md`: what each layer covers, how to run, how to add a test, how parallel
  databases work, troubleshooting.

## Out of scope
- Visual regression snapshots, load testing, mobile device farms.

## Acceptance
- Timings before and after on Kamran's laptop (Docker) and in the builder session, for
  `make test` and `make e2e`, in the REPORT; target: `make test` under 60 s and `make e2e`
  at least 2× faster than before.
- `make test` and `make e2e` green with parallel workers 3 times in a row (no flaky test; any
  flaky test found is fixed or marked and listed).
- KEY test: two e2e specs that write the same fixture data run at the same time on different
  workers without interfering (each asserts its own data only); red proof by forcing both
  workers onto one database.
- GitHub CI no longer has an e2e job and is still green.

## Notes
- Decision (Kamran, 2026-11-29): Playwright e2e always run locally, not in GitHub CI; speed
  matters because every future feature pays the test time.
