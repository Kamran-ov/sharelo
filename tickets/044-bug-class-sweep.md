---
id: 044
title: Bug-class sweep — check tabloto's known bug classes in sharelo, test or fix each
status: in-review
risk: normal
depends_on: [039, 042]
pr: 58
---

## Goal
Every bug class from `docs/tabloto-review.md` section 3 not already covered by 037–043 is
either proven absent by a test or fixed with a test. The result is a table in the REPORT.

## Scope
For each class below: write the test that would catch it in sharelo; if it fails, fix the
code; record "absent (test X)" or "fixed (test X, commit)".
- 5 `get_or_create` through a filtering manager (soft-delete managers: budgets, merchant
  memory, shop rules, group links); add a lint like tabloto's check-scoped-upserts.
- 6 Seeds via `get_or_create(defaults=…)` never update old databases (category seed,
  category defaults, e2e fixtures).
- 7 Every reader of "net" uses `balances.net_balances` (summary, notifications, member
  summaries, Insights) with the same deleted/personal predicate.
- 8 `PendingBankRow` snapshot vs the expense edited later.
- 9 Missing input silently becomes 0 or equal (all-zero shares, 0% for everyone, member who
  left in a category default, missing rate must be `no_rate`, never 1.0).
- 10 Batch jobs without per-item isolation (`send_notifications`, `run_daily` generate-due,
  guest adoption).
- 11 Recorded outcome lies (notification marked sent before success; console email backend
  in production → refuse boot with `HTTPS=1` and no email key, or loud Settings banner).
- 12 Recipients captured once (removed member or inactive link still receives pushes).
- 13 Number rendering (long amounts, `rate_used` precision, budget percentages, locale).
- 17 Guard vitest banning `toISOString().slice` in `src/`.
- 18 Timestamps shown in the phone's zone while abroad (created_at, settlement times, last
  run): decide and test the display rule (group's zone).
- 19 Inclusive date range vs datetime columns (`created_at`, `decided_at` filters).
- 20 Tests depending on the real calendar: a meta-test running date-sensitive suites at 7
  frozen "todays" (1 Jan, end of Feb, the 1st, the 31st, 31 Dec, 29 Feb, a Sunday→Monday).
- 23 Effect dependency re-fetch loops (`ExpenseSheet` rate preview, filter sheet, share sheet):
  one request per open.
- 24 First POST after Google sign-in and after password-reset confirm (CSRF rotation).
- 25 Health check URL/host used by `autodeploy.sh` passes `ALLOWED_HOSTS`; add `/api/health`
  answered before host validation without touching the database.
- 31 e2e specs that register many accounts don't hit throttles (raise limits under `E2E=1`
  explicitly, documented).
- 32 390 px overflow with long merchant names, long category paths, amounts like 12,345.67:
  long-text fixture in the design e2e.

## Acceptance
- REPORT contains the table: class | test name | absent/fixed | commit.
- Every new test has a red proof (planted bug) listed.
- All suites green.
