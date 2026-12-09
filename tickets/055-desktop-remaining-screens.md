---
id: 055
title: Desktop layout, part 4 — settings, groups, account and the remaining screens
status: in-review
risk: normal
depends_on: [053, 054]
pr: 80
---

## Goal
Finish the desktop version: every remaining screen has a desktop layout following
`docs/design/desktop.md`, so no screen on a PC falls back to the phone column. Phone unchanged
(052 rules).

## Scope
1. **Settings**: two-column layout: section list on the left (Account, Main group, Budgets,
   Categories, Shop rules, Members, Data export, Danger zone), the section's form on the right.
   Budgets, categories and shop rules (021) as editable tables.
2. **Groups overview** (desktop Home landing when no group is open): a table of groups with
   members, currency, my balance, last activity, solo/linked marks; "New group" in the side panel.
3. **Group members / share link / placeholders / claim** (017/018): members table with status
   (account, placeholder, guest), actions inline; share link panel.
4. **Search results** (034) as a table with the matched text highlighted.
5. **Login, sign-up, claim pages**: a centred desktop form layout (these may stay simple; no
   phone frame look).
6. A sweep: open every route at 1440×900 and list it in the REPORT with "desktop layout: yes";
   any route without one is either done here or listed with a reason.

## Acceptance
- Every route in the router has a desktop screenshot at 1440×900 (light and dark) in
  `docs/screenshots/055/`, and an e2e test fails if any route at 1440 px renders the phone
  bottom nav (KEY).
- Settings: change budget inline in the table → saved (e2e).
- Phone: all existing phone e2e tests pass unchanged.
