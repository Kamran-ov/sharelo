---
id: 084
title: Ready for strangers — limits, overview for the operator, privacy page
status: in-review
risk: risky
depends_on: [083]
pr: 140
---

## Goal
Sign-up is open on the internet. One small server must not be filled up by one account, and people who give their
spending data to a stranger's server must be told what happens to it.

## Scope
1. **Limits per account**, set in one place with values from the environment: groups, members per group, expenses per day,
   rows per import, receipt storage. Reaching one gives a clear message and never loses what the user typed.
2. **Accounts that exist before this ticket, and accounts the operator marks, have no limits.** Household use must not break.
3. **Unconfirmed email**: can look around and add expenses, but cannot invite people, upload receipts or trigger emails to
   others. Accounts never confirmed and never used are deleted after 30 days, with a reminder before. Accounts from before
   this ticket are never deleted by this rule.
4. **Sign-up protection**: attempts per address and per network, and a switch to close sign-up at once. Share links keep
   working when it is closed.
5. **Operator page** (extends the health page): number of accounts, sign-ups per day, storage per account, accounts near a
   limit, block and unblock. It shows no expense, description or amount of anybody.
6. **Privacy page and terms**, linked from sign-up and Account, written from what the app really does: what is stored,
   that the operator can technically read the database, which services get data (Cloudflare, Brevo, AWS, the exchange rate
   sources, push services), how long backups are kept, how to export and delete an account. Operator name and contact come from
   the environment; missing values are shown on the health page as a problem.
7. Deleted accounts: the page says how long the data stays in backups, and that matches the real settings.

## Notes
- The texts are a draft for the operator to read and approve before release. The REPORT prints both in full, and lists every
  statement with the place in the code or settings that makes it true.

## Acceptance
- An account from before the ticket goes over every limit without a message (pytest, KEY).
- Each limit: one below works, at the limit gives the message (pytest).
- The clean-up deletes an unused unconfirmed new account and none of: old, confirmed, member of a group with expenses
  (pytest, KEY).
- The operator page and its API contain no descriptions or amounts (pytest, KEY).
- A blocked account is signed out everywhere; other members keep the group and the balances (pytest).
- Screenshots light/dark, both viewports.
