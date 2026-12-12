# ADR 010 — Row ids for mapped (user-defined) bank formats

Status: accepted (ticket 041). Ticket 041's text and ticket 042's Scope/Acceptance call this
"ADR-003"; 003 was already the server-deploy ADR, so **042's "ADR-003" is this ADR**.

## Context

Revolut and Wise have frozen ids (ADR 002). A bank mapped by a user (042's `BankFormat`) has no
balance column and often no transaction id, so two identical €1.20 coffees on one day would
collide on any recipe built from the row alone. A recipe freezes the moment a real file is
staged: changing it re-stages every row of that bank.

## Decision

Implemented in `backend/importers/banks/mapped.py`, pure:

- **With a reference column** (a bank transaction id): `bkref:<format_id>:<reference stripped>`.
  A reference longer than 150 characters, or blank on a money-out line, is a bad row. A
  reference repeated anywhere in the file (money in too) refuses the whole file with
  `reference_not_unique`, naming every line — never merged into one id.
- **Without**: `bk:<format_id>:` + `sha256` over the `\x1f`-joined
  `[format_id, ISO date, positive money-out cents, normalised description, occurrence]`.
  Normalised description = the 1–3 mapped description columns joined with `" · "` (blanks
  dropped), NFC, whitespace collapsed, casefolded. `occurrence` = how many earlier money-out
  lines **of the same file** have the same (date, cents, normalised description), from 0 in file
  order. Two identical coffees → 0 and 1 → two ids; the same file again → the same two ids →
  0 new through the unique `(source, external_id, group)`.
- `format_id` = `BankFormat.pk`. 042 must never reuse or renumber it and soft-deletes formats.
- Ids are computed over the whole file **before** an upload's `from_date` drops older rows.
- Revolut (`rv:`) and Wise (`wise:`) recipes and date readers are unchanged; the 020 fixtures'
  ids are pinned literally by `test_revolut_and_wise_fixture_ids_are_frozen`.

## Safety net: `possibly_reimported`

Deleting and recreating a format gives a new `format_id`, so every row of a re-uploaded file
gets a new id under **both** recipes. A pending row whose id starts with `rv:`, `bk:` or
`bkref:` is flagged `possibly_reimported` when a row of an **earlier batch** (same group, source
and uploader, any status) has the same date, amount and currency. It is computed on every read,
like ADR 009, kept out of bulk accept (re-checked inside the row lock), and still decidable with
a single tap. Wise ids are the bank's transfer id alone and are never flagged.

The reference stays scoped by `format_id` instead of group + reference: two banks in one group
can issue the same reference string, and a group-wide key would silently skip the second bank's
row. The format-scoped key plus the flag can only over-warn.

## Trade-offs recorded

- Currency is not in the recipe (as the ticket specified): two same-amount rows in two
  currencies on one day get occurrences 0 and 1.
- Occurrence depends on file order only among identical lines, so a bank that reorders
  identical lines still yields the same id set.
- A bank editing a description between exports creates a new id; the flag catches it.

## Hand-over to 042

041 proves the id half of "re-upload → 0 new" (`test_same_mapped_file_parsed_twice_gives_identical_ids`).
The staging half — a mapped file uploaded twice through `POST bank-imports/` gives 0 new, and a
recreated format's re-upload is all flagged — is owned by ticket 042 (Acceptance "Re-upload →
no duplicates"), which must test it end to end.

## Addendum (ticket 042)

- Mapped rows are staged with the source value **`bank`** (`ledger.Source.BANK`,
  `importers.BankSource.BANK`); the format is in the id (`bk:<format_id>:` / `bkref:<format_id>:`).
  Expenses created from them carry `source = "bank"`.
- `format_id` = `BankFormat.pk`. `remap` (Edit format) keeps the pk, so a mapping edit that
  leaves the date, amount and description columns alone keeps every id. Changing the description
  or date mapping changes the content ids of the same lines; the `possibly_reimported` flag
  catches the overlap, as for a recreated format.
- The staging half is now tested end to end through the upload:
  `test_mapped_reupload_creates_no_duplicates` and
  `test_recreated_format_reupload_is_all_flagged_through_the_upload`
  (`backend/tests/test_importers_bank_formats.py`).
- Recognition and the wizard are recorded in ADR 011.

## Addendum (ticket 060)

- **Money-in rows** (staged only when a format has "Import money in" on) take the same recipe
  under their own prefix: `bkin:<format_id>:` + the `bk:` sha over (format_id, date, positive
  cents, normalised description, occurrence among identical *money-in* lines). FROZEN, pinned in
  `test_in_and_out_rows_with_same_text_get_distinct_ids`. With a reference column every row is
  `bkref:<format_id>:<ref>` whatever its direction.
- A reference is checked for uniqueness only among lines that become rows; a skipped line
  (status, direction `skip`, zero, money in off) never collides.
- `format_id` belongs to a person since 060 (ADR 019): two people reading one statement get two
  id sets; `review.reimport_candidates` flags the second.

## Addendum (ticket 061)

- **Lines sharing a reference.** Among the lines that became rows, a line whose every mapped
  cell (collapsed spaces) equals an earlier line with the same reference is not a row (skip
  reason `identical_line`). The rest, when they share date and direction and no two have the same
  (currency, amount after fee), are the parts 1…N (file order) of one payment. Anything else is
  still `reference_not_unique`, its message naming the cause. Different dates stay refused: one
  id across days is not one payment, and merging would drop money.
- **Part ids** (FROZEN): `bkpart:<format_id>:<CUR>:<cents>:<ref>` — reference last so
  `split(":", 4)` parses it; file order is not in it. A single-line reference keeps
  `bkref:<format_id>:<ref>` unchanged. No staged row could hold a `bkpart:` id or a repeated
  `bkref:` before 061 (those files were refused), so no existing id changes.
- **Payment key** = `bkref:<format_id>:<ref>`, stored on every reference-read row from 061 on
  (`payment_key`; earlier rows are found by `external_id`). A merged payment's ONE expense uses
  it as `external_id`.
- **Across files**, staging compares a row's identity (date, direction, currency, amount) with
  the rows the group already holds under its key: the same identity is a duplicate; a new one is
  staged on its own under the part recipe (`joined_earlier`), keeping the key. Pinned in
  `test_part_ids_do_not_depend_on_line_order`, `test_a_reference_on_one_line_keeps_its_frozen_id`
  and the three cross-file tests in `backend/tests/test_importers_bank_split_payments.py`.
- `bkpart:` is in `review.REIMPORT_ID_PREFIXES`/`FORMAT_ID_PREFIXES`; `_reference` reads its ref.
