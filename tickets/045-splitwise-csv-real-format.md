---
id: 045
title: Splitwise CSV — real export format, "paid for themselves" rows, name prefixes
status: in-review
risk: risky
depends_on: [044]
pr: 61
---

## Goal
Real Splitwise exports import correctly, including the rows Splitwise exports without any
payer information: an expense one person paid for themselves (all person columns 0.00). Users
who marked such rows with a name prefix in the description ("Alex- coffee") get them assigned
to the right person automatically; any row still unclear is decided in the preview with one
tap. Closes issue #49.

## Real format (from Kamran's export, anonymised fixture
`backend/tests/fixtures/splitwise_csv/real_anonymised.csv`, committed with this ticket)
- Header `Date,Description,Category,Cost,Currency,<person>,<person>`, then an EMPTY line, then
  rows; an empty line before the last row.
- Last row: `<export date>,Total balance, , ,<currency>,<net>,<net>` — Category and Cost are a
  single space, not empty.
- Person cells are signed nets; every row's nets sum to 0; the person columns sum to the
  Total balance row (verified on the fixture: both 0.00).
- Payment rows: Category `Payment`, Description `<A> paid <B>`, the payer's cell positive.
- Category text is either a sub-category name (`Groceries`, `Dining out`, `Plane`, `Car`,
  `Gas/fuel`, `Bus/train`, `Sports`, `Liquor`, `Household supplies`) or
  `<Parent> - Other` (`Food and drink - Other`, `Life - Other`, `Entertainment - Other`).
- Zero-net rows: all person cells `0.00` with a non-zero Cost — a personal expense, payer not
  in the file (3 such rows in the fixture: `Sam- flight a-b`, `Alex- bachata`, `Alex- coffee`).

## Scope
- Parser accepts the format above exactly (blank lines, the space-only cells on the Total
  balance row, `<Parent> - Other` categories mapped to that parent's "Other" child; plain names
  mapped by sub-category name; unknown → Uncategorized, counted).
- Zero-net rows become **personal** expenses (one payer, owed = cost for that person, no effect
  on balances). This is a general limitation of Splitwise's CSV (it never says who paid for
  themselves), so the default works for everyone with no conventions:
  1. **Default — ask**: the preview has a section "N expenses someone paid for themselves —
     Splitwise's export doesn't say who" with a per-row choice of the group's members, plus
     bulk actions "assign all to <member>" and "skip these rows" (skipped rows are counted,
     not imported; balances are unaffected either way).
  2. **Optional rule — description marker (prefix or suffix)**: a separate "Advanced" step
     between Match people and Preview, OFF by default with EMPTY fields. When turned on, the
     user enters per person a marker text and where it sits: **at the start** (e.g. `Kami-`,
     `K:`) or **at the end** (e.g. `(K)`, `- kami`). Matching is case-insensitive and ignores
     surrounding spaces; a row matching one person's marker is assigned to that person and the
     marker is removed from the stored description ("Kami- coffee" → "coffee",
     "Coffee (K)" → "Coffee"). A row matching markers of two people stays unresolved. A live
     counter shows "markers matched 3 of 3 personal rows". Nothing is pre-filled and nothing is
     assumed when the step is off; markers only apply to zero-net rows.
  3. Hint in the upload step: "Importing through the Splitwise API (see docs/ops.md) keeps who
     paid for every row; the CSV loses it for personal expenses."
  Import stays disabled until every zero-net row is assigned or skipped.
- Preview shows the counts: expenses, payments, personal (by prefix / chosen by hand),
  skipped, and the balance check against the Total balance row (must match, as in 035).
- The same rules apply to the API importer from 019 only where it has the same gap (it has
  real paid/owed shares, so normally not needed; document if not applicable).

## Out of scope
- Guessing the payer from anything other than the prefix (amounts, dates, history).

## Acceptance
- Import of `real_anonymised.csv` with prefixes `Sam`/`Alex`: 66 expenses + 1 payment + 3
  personal (2 for Alex, 1 for Sam), descriptions without the prefix; balances after import
  equal the Total balance row (0.00 / 0.00) (KEY test: treating zero-net rows as 50/50 must
  fail the balance check — pair test).
- Default (prefix rule off): the 3 rows appear as unresolved and Import is disabled; choosing a
  person for each, "assign all", or "skip these rows" enables it; skip imports 66 + 1 and
  counts 3 skipped.
- Marker step on with start markers `Sam-`/`Alex-`: the 3 rows are assigned automatically
  (2 Alex, 1 Sam) and stored without the marker. A suffix marker fixture (`Coffee (A)`) is
  assigned the same way; a row matching two people's markers stays unresolved.
- `Food and drink - Other` → Food and drink / Other; `Life - Other` → Life / Other.
- Re-upload of the same file creates nothing (035's dedupe holds with the new rows).
- Insights after import: the personal rows count for the chosen person only.
- e2e (local, screenshots): match step with prefix fields; preview with the personal-rows
  section; import result.
- Close issue #49 with a comment linking the merged PR.

## Notes
- Decision (Kamran, 2026-12-05): Splitwise CSV loses who paid for themselves. The app must
  work for any user without conventions (ask / assign all / skip); a description-prefix rule
  is an optional, off-by-default helper, never a built-in assumption. Never guess silently.
- Row counts above are from the fixture; the builder recounts and states them in the plan.
