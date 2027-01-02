---
id: 060
title: Bank formats live in the account; import only with a saved format, then review
status: done
risk: normal
depends_on: [059]
pr: 89
---

## Goal
Importing a real Wise CSV failed in production (2026-12-10): the page claims Wise and Revolut are
known but did not recognise the file; the wizard could not express Wise's IN/OUT column; and
"Save and import" imported at once instead of going to review.

New model (operator decision): **no built-in bank presets at all**. Bank exports change over
time, so every bank — Wise and Revolut included — is a **format the user creates in their
account** from a sample file. Importing into a group only uses an already saved format and always
ends in review. One clear flow, one review page.

```
Account settings › Bank formats › Create format (sample file → map → save)
Group › Import from bank › choose one of my formats › upload file › Review (edit, categorise) › Import
```

## Scope
1. **Remove presets**: delete every built-in bank preset/parser from the user flow (020/042),
   and the "already known: Wise, Revolut…" text. Plan lists what exists today and how existing
   saved formats and any format already used by an import move to the new model (data migration:
   a format becomes owned by the profile that created/used it). Nothing the operator already
   imported changes.
2. **Bank formats in Account settings** (app level, next to Categories from 058; not in group
   settings), owned by the **profile** (each person has their own banks; not shared).
   - List: name, file type, columns count, last used, "used in N imports".
   - **Create**: name ("Wise EUR"), upload a sample file (**CSV or XLSX**; XLSX: choose the sheet),
     then map (items 3–8), live preview, Save. Nothing is imported here.
   - **Edit**: change any setting using the stored column headers, or upload a new sample file
     (e.g. the bank changed its export); show which columns are new/missing compared to the saved
     format before saving.
   - **Delete** with confirm (past imports keep their rows; only the format goes).
3. **Upload control**: a real button ("Choose file") + drag-and-drop, file name shown after
   choosing; big tap target on phone. Not a text link.
4. **Amount mode** (one choice, then matching column roles):
   a) one signed amount column, with "money out is negative / positive";
   b) **amount + direction column**: map a Direction column and list which values mean money
      out, money in, and which to skip (values found in the sample are offered as chips, e.g.
      OUT / IN / NEUTRAL);
   c) separate Money out and Money in columns.
5. **Row filters**: optional Status column with "keep only rows whose status is …" (values from
   the sample as chips); skipped rows counted with reasons in the import summary.
6. **Money in**: option "Import money in", off by default, saved with the format. When on, money-in
   rows reach review marked as income/refund for a per-row decision.
7. **One column, one role**: a role already used disappears from the other dropdowns (except
   Ignore and Hint); setting a column back to Ignore frees it.
8. **Roles**: Date, Amount (+ Direction / Money in / Money out per mode), Currency,
   Shop/merchant, Description, **Bank row id** (duplicate detection 040), **Hint** (any number of
   columns, e.g. a bank's own category or note: shown read-only next to each row in review, and
   given to merchant memory as context), Status, Ignore.
   Date formats include date-time (`YYYY-MM-DD HH:MM:SS`), auto-detected from the sample.
   Decimal/thousands/encoding/separator as today; without a Currency column rows use the group's
   currency (say so).
9. **Live preview** of the first 10 parsed rows (date, amount, currency, shop, in/out, hints,
   would-skip reason) that updates while mapping. Desktop: dropdowns above each column of the
   sample table (053 rule) with sticky first column; phone: one card per column with its dropdown.
10. **Import in a group**: Group › Import from bank: pick one of **my** formats (dropdown; empty
    state links to Account › Bank formats › Create), upload the file. If the file's columns do not
    match the format, stop with a clear message (missing/extra columns) and a button "Edit format
    with this file". Otherwise go straight to **Review** (021/040/053: desktop = the editable table,
    phone = cards): set description, category, split, personal/shared, duplicates, then Import.
    Nothing is written as expenses before Import in review.

## Fixture
An anonymised Wise-like CSV in `backend/tests/fixtures/bank/` with this header (real export,
2026-12): `ID, Status, Direction, Created on, Finished on, Source fee amount, Source fee currency,
Target fee amount, Target fee currency, Source name, Source amount (after fees), Source currency,
Target name, Target amount (after fees), Target currency, Exchange rate, Reference, Batch,
Created by, Category, Note` — ≥ 15 rows: OUT card payments in EUR and GBP, IN, NEUTRAL, a
CANCELLED and a REFUNDED status, `YYYY-MM-DD HH:MM:SS` dates, positive amounts. Also a small XLSX
fixture of another made-up bank using a signed amount column. The tests use these only as
user-created formats, never as presets.

## Acceptance
- No preset exists: a Wise file with no saved format is not recognised; the import page offers
  only my formats (pytest + e2e, KEY: fails if any built-in preset is matched).
- Create "Wise" format from the fixture: direction mode OUT=out, IN=in, NEUTRAL=skip; status keep
  COMPLETED; money in off. Import into a group → review shows only OUT COMPLETED rows; summary
  counts IN, NEUTRAL, CANCELLED, REFUNDED as skipped with reasons (pytest).
- Save format / upload never creates expenses; expenses appear only after Import in review (pytest).
- File with a missing column → clear error + "Edit format with this file" (e2e).
- Edit format with a new sample shows new/missing columns (vitest).
- Re-import of the same file → all rows flagged duplicate via Bank row id (pytest).
- One role per column (vitest); formats are per profile — the partner does not see Kamran's (pytest).
- XLSX fixture imports through its format (pytest).
- Screenshots light/dark, phone and desktop: Bank formats list, create (upload, direction mode,
  live preview), mismatch error, review with hints.
