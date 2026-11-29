---
id: 042
title: Bank format wizard — map any bank's CSV once, recognise it automatically afterwards
status: in-review
risk: risky
depends_on: [041]
pr: 56
---

## Goal
Uploading a CSV from a bank Sharelo does not know opens a short wizard instead of an error:
the app guesses the columns, the user confirms them with a live preview, and every later
upload with the same headers is recognised and imported directly. Source:
`docs/tabloto-review.md` Top 10 #3 and the file/column-mapping table.

## Scope
- Sniff (stores nothing): encoding (UTF-8, UTF-8-sig, cp1252/latin-1), delimiter, header row
  (1–50, skipping account-info lines above it), and a per-field guess from a header vocabulary
  in English and Italian (Date/Data contabile/Data valuta, Amount/Importo, Debit/Dare,
  Credit/Avere, Description/Descrizione/Causale, Reference/Riferimento, Currency/Divisa …).
  Returns the guesses and the first 50 lines.
- Mapping fields: date column + format; amount as one signed column OR debit/credit columns;
  decimal and thousands separators; 1–3 description columns joined with " · "; optional
  merchant column; optional reference column; optional currency column (else group currency);
  "money out is negative / positive"; rows without date and amount skipped.
- `BankFormat` model: group, name (e.g. "Intesa Sanpaolo"), header fingerprint (SHA-256 of the
  sorted normalised header set), mapping JSON, created_by, last_used_at. Revolut and Wise stay
  built in.
- Wizard (Expenses → Import bank file, unknown file): 1) "We don't know this bank yet — name
  it"; 2) one dropdown per field, pre-filled from the guesses; 3) preview of 10 parsed rows
  with per-cell errors; Save enabled only when the preview is clean; 4) continue to the normal
  review list (040).
- Later uploads: fingerprint match → that format is used automatically, with a small "Read as
  Intesa Sanpaolo · change" link. Renamed/missing header → clear error naming the column, with
  "Edit format".
- Settings → "Bank formats": list, rename, edit, delete.
- Row ids per ADR-003 (041).

## Out of scope
- XLSX/PDF statements (CSV only), per-bank-account objects, sharing formats between groups.

## Acceptance
- Fixtures: Italian Dare/Avere export with 3 info lines above the header and decimal comma;
  English signed-amount export; semicolon-delimited cp1252 file. Sniff guesses all fields
  correctly for the first two; the preview of each parses to the expected cents.
- Save blocked while any preview cell has an error (KEY pair: fixing the mapping enables it).
- Second upload of the same bank (reordered columns) → recognised by fingerprint, no wizard.
- Header renamed → error names the column; Edit format fixes it.
- Re-upload → no duplicates (ADR-003).
- e2e (local, screenshots): unknown file → wizard steps → review list; second upload goes
  straight to review.
