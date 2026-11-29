---
id: 035
title: Splitwise CSV import page — upload export, match people, preview, import, check
status: in-review
risk: risky
depends_on: [034]
pr: 48
---

## Goal
Anyone moving from Splitwise uploads the CSV that Splitwise exports per group, taps which
Splitwise person is which member, sees a preview, and imports. Re-uploading the same file
creates nothing new. Balances after import equal Splitwise's final balances.

## Scope
- Parser `importers/splitwise/csv.py` for Splitwise's group CSV export: header
  `Date,Description,Category,Cost,Currency,<Person 1>,<Person 2>,…`; one row per expense or
  payment; person columns hold each person's net effect for that row (positive = paid more than
  their share); the last line is the "Total balance" row. Columns read by name; date format and
  decimal format detected; amounts parsed as text to integer cents (no float).
- Mapping rows to our model:
  - Category "Payment" → Settlement from the negative person to the positive person.
  - Other rows → Expense. Paid/owed per person are derived from the net columns: the people
    with positive net are payers (single positive → that person paid the full cost; several
    positive → each paid `owed + net`, with owed split as below); owed shares = cost − net for
    the payer, −net for the others. Rows whose numbers do not reconcile to `cost` (Splitwise
    rounding) put the leftover cent on the lowest member id and are counted.
  - Category text → our seeded categories (same names as Splitwise); unknown → Uncategorized.
  - `source="splitwise"`, `external_id` = stable hash of (group file id, date, description,
    cost, person columns, row index within identical duplicates) so re-upload skips rows.
  - The "Total balance" row is not imported; it is used for the check.
- Page: Group Settings → "Import from Splitwise" (also offered on an empty group):
  1. Upload CSV → shows file summary (rows, date range, people found, currency).
  2. Match people: each Splitwise name → a member of this group, or "add as new person"
     (placeholder from 017). Exact name matches pre-selected.
  3. Preview: first 20 rows as they will look, counts (expenses, payments, skipped), and the
     balances the import will produce next to Splitwise's "Total balance" row — must be equal
     before Import is enabled.
  4. Import → ImportBatch, result counts, link to Expenses.
- A group's currency must equal the file's currency (multi-currency files: rows in other
  currencies converted with `rate_used` from our rates, flagged in the preview).
- The API importer from 019 stays for power users; both share the category mapping.

## Out of scope
- Importing several groups from one file, Splitwise friends outside groups, receipts.

## Acceptance
- Fixtures (hand-written, anonymised, in Splitwise's export layout): 2-person home group with
  equal, unequal, "paid for other" rows and payments; 4-person trip with a multi-payer row and
  a rounding cent; a file with a decimal comma.
- After import, `net_balances` equal the file's "Total balance" row exactly (KEY test: removing
  the payment-row handling must fail it).
- Re-upload of the same file → created 0, skipped N; an overlapping newer export imports only
  the new rows.
- Preview refuses Import when balances do not match, and says which person differs.
- No `float(` in the new module (grep test).
- e2e (local, screenshots): upload → match → preview with matching balances → import → list.
- REPORT states the parser was built against the documented layout and fixtures; Kamran
  verifies with his real exports (open a `needs-operator` issue asking for one anonymised
  real file if any column assumption is uncertain).

## Notes
- Decision (Kamran, 2026-11-29): other people moving from Splitwise must be able to do this
  from the app with the exported CSV; the CSV is the main path, the API command the backup.
