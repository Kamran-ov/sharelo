---
id: 032
title: Expense search and filters with a total of the results
status: in-review
risk: normal
depends_on: [030]
pr: 44
---

## Goal
Answer questions like "how much did we pay Esselunga in 2025?" in a few taps: search and filter
the expense list and see the total of what matches.

## Scope
- API: `GET groups/{id}/expenses/` gains `q` (description, notes, merchant key; case- and
  accent-insensitive), `category` (level 1 includes children), `merchant`, `payer`, `from`,
  `to`, `min_amount`, `max_amount`, `source` (manual/bank/splitwise/recurring); response adds
  `summary: {count, total_cents, our_share_cents}`. Postgres trigram or `unaccent` index so a
  5-year history stays fast (assert query count and that the index is used via EXPLAIN in a
  test).
- Home-wide search: `GET home/expenses/?…` across Home and linked groups (same filters, amounts
  converted like Insights).
- UI: search field at the top of Expenses; "Filters" sheet (date presets: this month, last
  month, this year, last year, custom; category; payer; amount range; source); active filters
  as removable chips; a sticky result bar "37 expenses · 1,840.20 · our share 920.10".
- Insights links (top shops, category rows) open the list with the matching filter applied.

## Out of scope
- Saved searches, export of results (later "Export" ticket).

## Acceptance
- "esselunga" with year 2025 returns all Esselunga rows of 2025 whatever the bank spelling,
  and the summary equals the sum of those rows (KEY: a 2024 row on 31 Dec 23:30 Rome time must
  be excluded — date boundary by the group's date, not UTC).
- Accent-insensitive: "cafe" finds "Café".
- Combined filters AND together; removing a chip updates results.
- Query count bounded; trigram/unaccent index present in the migration.
- e2e screenshots: search, filter sheet, result bar.
