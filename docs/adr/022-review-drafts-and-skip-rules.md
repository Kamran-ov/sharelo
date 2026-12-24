# ADR 022 — Always-skip rules match the whole shop; drafts store only what differs

Status: accepted (ticket 064).

## Always skip

- An always-skip rule is a `ShopRule` with `action = skip`, no category and no split. One table, so a
  shop has **one saved answer**: `save_rule` / `save_skip_rule` end the live rules of the other action with
  the same `merchant_key`, in the same transaction.
- It matches when `merchant_key(rule) == merchant_key(row)`, **never by containment** as add rules do (021).
  An add rule only pre-fills a row somebody looks at; a skip rule acts at import without a look, and "Bar"
  must not skip "Barber". An empty key matches nothing. Money out only: a skipped refund must not hide the
  shop's purchases, or the other way round.
- `shop_rules.applicable_rule` is the only matcher. Staging and `suggest_many` both call it. Order: add rules
  when one has exactly the row's text → always-skip → own name → contained add rule → history → hint.
- Rules are the group's, like every shop rule, so a skip also covers a partner's import. The rows are in
  Skipped with the reason and Undo.

## Own names

Equality of the whole normalised text with the shop, the description or a Hint value; never a part. Only the
**uploader's** list is read: a partner's payment to me is a real payment, and my names are private. It
suggests Skip and never decides.

## Drafts

- `BankRowDraft` holds the fields that differ from the suggestion; null means "as suggested", so an untouched
  field keeps following rules added later.
- It exists only while its row is pending. Every decision deletes it in its own transaction, and a save checks
  the status under the same row lock, so a late autosave cannot leave one behind.
- `include = true` counts as "add anyway" only for the flag the person saw (`seen_flag`). Flags are computed per
  read (ADR 009), so one can appear after the tick.
- Import sends the rows as shown on the page, not the saved drafts. A save that failed or is still on its way
  can therefore never change what is written.

## Skip by column value

A listed value is skipped; a value the sample never had is **kept and marked**, the opposite of the Status keep
list, because a new kind of line must not disappear into a count. Skip columns are left out of 061's
identical-line comparison, so adding a rule cannot make a readable file fail, and row ids (ADR 010) are
unchanged.
