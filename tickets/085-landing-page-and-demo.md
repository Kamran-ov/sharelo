---
id: 085
title: Landing page and a demo without an account
status: in-review
risk: normal
depends_on: [084]
pr: 141
---

## Goal
Somebody who opens the address without an account understands in ten seconds what Sharelo is, and can try it.

## Scope
1. **Landing page** at `/` for signed-out visitors: what it is in one sentence, three or four things it does well, real
   screenshots with invented data, `Try the demo`, `Create account`, `Sign in`. Signed-in people and the installed app go
   straight to the app, without a flash of the landing page. When sign-up is closed (084), that button is not shown.
2. Honest text: no invented numbers of users, reviews or logos of others. "Imports from Splitwise" is allowed as a
   description, with a line that Sharelo is not connected to Splitwise.
3. **Demo**: one tap opens an own copy of an invented household with a trip, budgets and a year of expenses. Everything can be
   clicked and changed. It is deleted after 24 hours. A line on top says "Demo" with a button to create an account.
4. The demo cannot reach anything outside itself: no email, push, receipts, imports, share links or payment details. Limits on
   demos per network and at the same time.
5. Demo data is not in backups, operator numbers or the restore check (068).
6. Design from the existing brand and tokens (`docs/design/README.md`), light and dark. Loads fast on a phone: under 200 KB
   before the pictures.
7. Page title, description and preview picture for shared links. Only the landing, privacy and terms pages may be found by
   search engines.

## Acceptance
- A demo session gets 404 for every group outside the demo, for each endpoint in the 067 list (pytest, KEY).
- Two visitors do not see each other's changes (pytest).
- Every blocked action in the demo says so in one sentence and sends nothing (pytest).
- After 24 hours nothing of a demo is left in the database (pytest, KEY).
- Signed-in user and installed app never see the landing page (e2e).
- Screenshots light/dark, both viewports: landing with sign-up open and closed, demo with its line on top.
