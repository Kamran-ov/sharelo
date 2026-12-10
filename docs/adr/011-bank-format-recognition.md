# ADR 011 — Recognising a user-mapped bank format

Status: superseded by [ADR 019](019-bank-formats-per-profile.md) (ticket 060): formats are
the person's own and picked explicitly; nothing is recognised.

## Context

Revolut and Wise are built in (ADR 002). Any other bank is mapped once by a user in the wizard
(`importers.BankFormat`) and must be recognised on every later upload without asking again.
sharelo has no bank-account object, so the file itself has to say which format it is.

## Decision

- **Fingerprint** = `sha256` of the `\x1f`-joined, sorted set of the header cells after
  `normalise_header` (NFC, collapsed spaces, casefold), blank cells dropped
  (`importers/banks/common.py:fingerprint`). A set, so reordered columns and a change of case or
  spacing keep it; a renamed, added or removed column changes it.
- **One live format per fingerprint per group** (partial unique index
  `uniq_live_bankformat_fingerprint`), so recognition is never ambiguous. Formats are per group,
  never shared between groups.
- **Upload order** (`staging.parse_file`): Revolut/Wise exactly as before → a live format of
  this group whose fingerprint appears on one of the first 50 non-blank lines → a near match
  (`bank_format_changed`) → `unknown_bank_format`, which opens the wizard. Info lines above the
  header (account, period, balance) may change between exports: the header row is found by its
  fingerprint, not stored.
- **Encoding is stored as `null` = the decode chain** (`utf-8-sig` strict → `cp1252` strict →
  `latin-1`), unless the user explicitly picks one in the wizard. An ASCII-only first export
  therefore never pins `utf-8`, and next month's `CAFFÈ` in cp1252 is still recognised. UTF-8
  bytes are never read as cp1252 because strict UTF-8 is tried first. An explicit encoding is
  tried strictly; a failure means "not this format" (and the near match names it).
- **The delimiter is stored** per format (what the user confirmed).
- **Near match, never a silent guess:** when no fingerprint matches, a live format sharing at
  least half of its columns with the file's sniffed header is reported as
  `bank_format_changed` with `data: {format, missing, added, delimiter, encoding}`. It is never
  sent without a reason: missing columns, added columns, a different delimiter or an explicit
  encoding that fails. A candidate with no nameable difference is not a near match. The file is
  never read with a format it does not match exactly.
- **A recognised format that fails to parse** (`bad_bank_row`, `reference_not_unique`,
  `amount_mixed_signs`) carries `data.format`, so the upload screen offers "Edit format".
- **Save guard:** `POST bank-formats/` and `remap` re-run the preview over the whole file and
  refuse `mapping_preview_errors` unless every line reads. The wizard's disabled Save button is a
  convenience, not the check.
- **Formats never stage.** The client sends the same file to `POST bank-imports/` after saving,
  so there is one staging path.
- **Editing keeps the pk** (`remap`), so the `format_id` inside row ids (ADR 010) is stable.
  Deleting is a soft delete and frees the fingerprint; a recreated format gets a new pk.

## Consequences

- A bank that renames one column needs one "Edit format"; the rest of the mapping is kept.
- A format edited to other description or date columns produces new `bk:` ids for the same lines
  (ADR 010 addendum); `possibly_reimported` flags the overlap.
- A user-forced `cp1252` meeting a later UTF-8 file with non-ASCII bytes decodes with mojibake in
  descriptions only (amounts and dates are ASCII); setting the encoding back to Automatic fixes it.
- Header rows beyond line 50 are not supported; such a bank always opens the wizard.
