---
id: 067
title: Security and speed check of the whole app, with fixes
status: in-review
risk: normal
depends_on: [066]
pr: 104
---

## Goal
The app is on the internet with several years of real household data, and was built quickly in 60+ tickets. Check it
as a whole once. Fix what is small, write tickets for what is not.

## Scope
1. **Who can see and change what**: list every API endpoint and, for each, test: not signed in, guest, member of
   another group, former member, member. Generate the list from the router, so that a new endpoint without a row
   fails the test.
2. **Sign-in and links**: attempt limits on sign-in, password reset and share-link claim; sessions end after a
   password change; share links can be replaced; responses do not reveal whether an email has an account.
3. **Files**: size and row limits for CSV and XLSX, zip bombs, and cells starting with `=`, `+`, `-`, `@` made safe
   in every export.
4. **Secrets and headers**: no key, token or email in logs; CSP and cookie settings checked against the running
   production build; dependencies checked for known problems (`pip-audit`, `npm audit`) and updated where safe.
5. **Speed**: test data with 40 groups and 10,000 expenses. Measure the groups list, Expenses, Balances, Insights,
   Compare people and bank review of 1,000 rows. Fix queries that grow with the number of rows. Give before/after
   times in the REPORT. Target: under 1 s per API answer on the test machine.
6. **Result**: `docs/security-check.md` with what was checked, found, fixed and left. A leftover that someone could
   use to read or change another person's data is not left: it is fixed here. Anything else that is not small becomes
   a ticket file with `status: draft`, for the operator to approve.

## Rules
- Test only against local containers. Never against the live address.
- No new features and no visual changes.

## Acceptance
- The endpoint list test fails when an endpoint is added without a row (KEY, shown red once).
- For every endpoint, outsider and former member get 404 or 403 and no data (pytest).
- Query-count tests for the measured pages.
- REPORT: table of findings with severity and what was done, and the before/after times.
