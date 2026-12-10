# ADR 019 — Bank formats belong to a person; no built-in banks

Status: accepted (ticket 060). Supersedes [ADR 011](011-bank-format-recognition.md); retires
[ADR 002](002-bank-row-ids.md) for new rows.

## Context

A real Wise export (2026-12) failed in production: its columns had nothing in common with the
built-in Wise parser (020), and the 042 wizard could not express its `Direction` column or its
`Status`. Bank exports change over time, so any built-in reader goes stale without warning.
042 also tied a format to a group and recognised it by its header set, so a person with two
groups mapped their bank twice, and two formats could not share one header ("Wise EUR",
"Wise GBP").

## Decision

- **No presets.** Every bank, Revolut and Wise included, is an `importers.BankFormat` that a
  person creates in their account (Settings › Bank formats) from a sample file (CSV or XLSX).
  `revolut.py`, `wise.py`, header detection, recognition and the near match are deleted.
- **A format is its owner's** (`BankFormat.owner` → `Profile`, CASCADE with the account,
  ADR 012). Nobody else sees, uses or edits it (404). It works in every group the owner is in.
- **The import names its format** (`POST groups/{id}/bank-imports/` field `format`, required).
  The file must have exactly the format's column set (found by its fingerprint in the first 50
  lines, any order); anything missing or extra is `bank_format_mismatch` with both lists, and
  the page offers "Edit format with this file". No file is ever guessed into a bank.
- **Reading a line** stays one function (`mapped._read_line`): status filter, then direction
  (`out` / `in` / `skip` values listed in the format; an unlisted value is a cell error, never a
  silent "out"), then date and amount, zero, then money in (staged as `direction = in` only when
  the format says "Import money in"). Skipped lines are counted per reason on `BankUpload`.
- **Money-in rows** can be skipped or linked to an expense (a refund noted against its
  purchase); they never become expenses, because no amount in the ledger is negative.
- **Duplicates across people.** The same joint statement read by two people's formats gets two
  sets of ids, so `ON CONFLICT` cannot stop the second copy. `review.reimport_candidates` flags
  every format-read row that repeats an earlier row of the group from any uploader (date, amount,
  currency, direction; references equal when both have one). It is a flag, not a refusal:
  two partners' real 3.50 coffees on one day are flagged too and "Add anyway" keeps both.

## Consequences

- Rows already imported keep their ids and sources (`rv:`, `wise:`, `bk:`, `bkref:`); nothing is
  rewritten. A Revolut file imported before 060 and uploaded again through a new format gets new
  ids and is flagged by the rule above.
- Migration `importers 0009` gives each 042 format to its creator's profile (a guest's to the
  last uploader through it; with nobody left it is soft-deleted) and records which format read
  each batch (`BankUpload`). Format pks never change, so ADR 010 ids stay valid.
- **Fees.** A format may map a **Fee** column, added (by magnitude) to what left the account, so
  an expense is what the bank debited — the 020 Revolut rule (money out = Fee − Amount), now a
  choice of the format: a card payment of 12.50 with a 0.30 fee imports 12.80, and a fee-only
  line (amount 0, fee 1.99) is a payment of 1.99. A format that maps no Fee imports Amount alone:
  every fee on a paying line is dropped and a fee-only line is skipped as `zero`. The editor
  guesses Fee from a column named "Fee"/"Fees"/"Commissione"; Revolut exports have one.
