# ADR 009 — "Possibly added by hand" is computed on every read, never stored

Status: accepted (ticket 040)

## Decision

A pending bank row is flagged "possibly added by hand" by one predicate,
`importers/banks/review.py:recorded_candidates`, evaluated whenever suggestions are computed
(the review list, `resolve_row`, `link_row`). A candidate is a **live** `manual` expense of the
group, with `original_currency = row.currency` and `original_amount_cents = row.amount_cents`
(the amount as typed: for a group-currency row that is the group-currency amount), paid in full
by the row's uploader (one `ExpensePayer` = the whole amount), dated within 3 days either side
(inclusive), and not already linked to a bank row (`status = linked`). Best match: closest date,
then the same `merchant_key`, then the lowest id. Nothing about the flag is written to the
database.

## Why not a stored flag

- A hand-typed expense entered **after** the upload must still flag the row; one deleted after
  the upload must stop flagging it. A stored flag would be stale in both cases, and stale in the
  dangerous direction for bulk accept.
- The cost is one query per read for all rows (`ExpensePayer` joined to its expense,
  amount/currency `IN`, date window), measured by `test_flags_need_one_query_for_many_rows`.

## Bulk accept re-checks inside the row lock

`resolve_many` never filters rows on the read-time flag. Each row goes through
`resolve_row(require_confident=True)`, which recomputes the suggestion **after** taking the row
lock and refuses `possibly_recorded` there. That single in-lock check is what stops a manual
expense typed between page load and confirm from being doubled (the KEY test of 040).

## Link learns no split

A Link records "this bank row is that hand-typed expense". It refreshes an existing merchant
memory's description and category but keeps its preset/params, and creates no memory when none
exists, because a hand-typed expense carries no preset and a guessed one would make the shop
`history`, and so bulk-eligible, with a split nobody chose. `_relearn` takes a memory's split
only from Shared/Personal rows and forgets a memory left with linked rows only.

## Each bulk row commits on its own

`resolve_many` and its view open no transaction (and `ATOMIC_REQUESTS` is not set), so each
row's `resolve_row` `atomic()` is the outermost block: its lock is released and its expense
committed before the next row starts, and an unexpected error keeps the rows already done
(`test_bulk_rows_commit_one_by_one`). Do not wrap the loop in a transaction.

**Addendum (041).** `possibly_reimported` (ADR 010) is the same kind of flag: computed per read by
`review.reimport_candidates`, refused by bulk only inside the row lock, never stored.
