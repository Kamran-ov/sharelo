---
id: 097
title: Browser tests that break when the date changes
status: ready
risk: normal
depends_on: [092]
pr:
---

## Goal
Seven browser tests failed on 1 January 2027: two year view tests expect "2026", and five found-payments tests have no data in
the current month on the 1st. Tests must give the same result on every day of the year.

## Scope
1. **Reproduce first**: run the seven tests with the date set to 1 January 2027 and name each failing test in the REPORT. Prove
   the cause of the five found-payments failures; the issue only calls it likely.
2. **Is it only the test?** Check what a user sees on the 1st of a month and on 1 January in Insights, the year view and
   found payments. A subscription that is still running must not disappear because the month has just begun. If the app
   is wrong, fix the app, with its own test.
3. Repair the seven tests by controlling the date, for the browser **and** the server together. Do not replace "2026" with
   "2027", skip a test, or make its check weaker.
4. Look for the same weakness in the other browser, backend and frontend tests: a fixed year, "days before today", end of month.
   Fix what is small; list the rest in the REPORT.
5. The way to set the date exists for tests only and cannot be switched on in production.
6. Write the rule in the test docs in two or three lines, so that new tests follow it.

## Acceptance
- The seven tests pass on 1 January, 28 February, 1 March, 15 July and 31 December (e2e, results in the REPORT, KEY).
- The full browser suite passes today and with the date set to the 1st of a month (e2e).
- A running subscription is visible on the 1st of a month (test, KEY).
- With production settings the date cannot be changed from outside (pytest, KEY).
- The GitHub issue about the seven failing browser tests is closed with a link to the PR.
