---
id: 092
title: Open-source files — licence, README, security, no real bank data
status: in-review
risk: normal
depends_on: [091]
pr: https://github.com/Kamran-ov/sharelo/pull/151
---

## Goal
The repo is public. A stranger should understand, install and safely use it. Short texts, plain language.

## Scope
1. **LICENSE**: the standard MIT text, "Copyright (c) 2026 Kamran Huseynov". Licence field set to MIT in package files that have one.
2. **Licences of others**: check backend and frontend packages, bundled fonts, icons and images. Add the notices they
   require. Anything that does not fit with publishing under MIT is listed in the REPORT; replacing it is not part of this ticket.
3. **README.md**: what Sharelo is, main features, 3-4 screenshots **with demo data only**, run it on a laptop, install it on a
   server (link to the existing docs), update, backup, licence. Keep what is still correct today.
4. **SECURITY.md**: report through GitHub private vulnerability reporting, not in a public issue; only the newest version gets
   fixes; no promised reply time.
5. **CONTRIBUTING.md**, one page at most: run the tests, PRs go to `develop`, personal project so replies can be slow. No
   contributor agreement.
6. **Real bank data out**: replace the real payment IDs and amounts in the Wise test file and in ticket 061 with invented
   ones, same format and same meaning for the test. Look for more in tests, docs and tickets. Name files only in the PR,
   commits and REPORT, **never the old values**.
7. No example contains a real server address, key or personal email. The public app address and the licence name may stay.

## Out of scope
Git history, GitHub settings, app features.

## Acceptance
- The laptop steps were followed from a fresh clone, using only the README; the REPORT shows the commands and results.
- Import tests pass with the invented data and still fail when the split-payment rule of 061 is broken (KEY).
- Every link in the new files works (test or REPORT).
- Screenshots contain no real name, amount or group.
