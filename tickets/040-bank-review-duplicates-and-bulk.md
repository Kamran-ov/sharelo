---
id: 040
title: Bank review — "already added by hand?" with Link, filter chips, bulk accept
status: in-review
risk: risky
depends_on: [036]
pr: 54
---

## Goal
The monthly bank review is fast and never double-counts: a row that one of us already typed by
hand is flagged with a one-tap Link, rows with a confident suggestion can be accepted in one go,
and the list can be filtered. Source: `docs/tabloto-review.md` Top 10 #1 and #2, review-flow
table.

## Scope
- Possibly added by hand: when staging/suggesting, look for a live `manual` expense in the
  group with the same amount (group currency), payer = the uploader's member, date within
  ±3 days, not already linked to a bank row. Flag the row `possibly_recorded` with that
  expense id (best match = closest date, then same merchant key).
- Review card for a flagged row: "Looks like Esselunga · 12 Nov you added by hand" with
  **Link** (sets `PendingBankRow.expense` to the existing expense, status `linked`, creates
  nothing, updates merchant memory with that expense's description/category) and **Add
  anyway**. Undo works for Link.
- Filter chips on the review list: To review · Suggested · Possibly added · Done · Skipped,
  with counts (`GET bank-rows/?state=`).
- Bulk accept: `POST bank-rows/resolve-suggested {row_ids | all}` → `review.resolve_many`.
  Only rows whose suggestion came from a shop rule or merchant memory and that carry no flag
  qualify. Each row resolves in its own savepoint under `select_for_update`; a row no longer
  pending or failing validation is reported with its code; the others commit.
- UI: "Accept 34 from your rules (812.40)" → confirm restating count and total → result
  summary with any refused rows listed. Undo stays per row.
- Resolving a row twice (two tabs, two people) → 409, never a second expense.

## Out of scope
- One-card-at-a-time review mode (possible later), own-account transfer detection.

## Acceptance
- Manual "Esselunga 42.10" on 12 Nov + bank row 42.10 on 13 Nov → flagged; Link creates no
  expense and the balances are unchanged (KEY: without the flag check the row would be added
  as a second expense — pair test).
- Different amount or payer, or date 4 days away → not flagged.
- Bulk with 5 qualifying + 1 flagged + 1 already resolved by someone else → 5 created, flagged
  untouched, 1 reported as `not_pending`; totals in the confirm equal the 5 rows.
- Concurrent resolve of one row → one expense, other request 409.
- e2e (local, screenshots): flagged card with Link; chips with counts; bulk confirm and result.
