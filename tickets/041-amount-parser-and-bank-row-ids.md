---
id: 041
title: Amount parser for any bank format, and a frozen row-id recipe for new banks (ADR)
status: in-review
risk: risky
depends_on: [040]
pr: 55
---

## Goal
The shared bank parser reads amounts the way European banks write them, and new (mapped) bank
formats get a duplicate-safe row id decided once in an ADR. Prepares the mapping wizard (042).
Source: `docs/tabloto-review.md` Top 10 #4 and #8, bug classes 14–16.

## Scope
- `common.parse_cents(text, decimal=".", thousands=None)`: decimal comma or point, thousands
  separators (`.`, `,`, space, NBSP, apostrophe), leading `+`/`-`, trailing minus, at most two
  decimals, integer arithmetic only; precise error codes (`amount_invalid`, `amount_too_many_decimals`).
- `debit_credit(debit_text, credit_text, spec)`: zero or blank on the unused side counts as
  empty; both filled → `amount_invalid`.
- Header normalisation helper (NFC, collapsed spaces, casefold) used by all bank parsers, so
  "Completed date" and "Completed Date" match.
- Date parsing with an explicit format (`DD.MM.YYYY`, `DD/MM/YYYY`, `YYYY-MM-DD`, `DD.MM.YY`
  = 20YY); never guessed per row.
- ADR `docs/adr/003-mapped-bank-row-ids.md`: for mapped formats the id is
  `sha256(format_id, date, amount_cents, normalised description, occurrence_index)`; if the
  format has a reference column, the reference alone is the id and a repeated reference refuses
  the file. A new id with the same (date, amount) as an existing row is flagged
  `possibly_reimported` (kept out of bulk accept). Revolut and Wise ids (ADR-002) stay frozen.
- Byte-identical file re-upload → friendly 409 "you already uploaded this file on 3 Nov"
  (`ImportBatch.file_sha256`).
- `from_date` option on upload: rows before it are counted as `before_start`, not staged.

## Acceptance
- Table test ≥ 40 amount strings (Italian, German, Swiss, English, negative forms) → exact
  cents or the right error code (KEY: "1.234,56" with decimal="," → 123456; the same string
  with decimal="." → error).
- Debit/credit cases including `0,00` on the unused side.
- Two identical 1.20 coffees on one day in a mapped file → two rows; re-upload → 0 new.
- Repeated reference value → file refused naming the rows.
- Revolut/Wise fixtures from 020 still produce exactly the same ids (frozen).
- No float or Decimal in `importers/banks/` (existing grep test stays green).
