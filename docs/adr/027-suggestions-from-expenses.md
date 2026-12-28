# ADR 027 — The add form suggests from the group's expenses, and asks instead of guessing

Status: accepted (ticket 069).

## Where suggestions come from

- The add form reads **the newest live expense per `merchant_key`** (`services/descriptions.py`). Nothing is stored. So typed
  expenses count as much as imports, five years of history work at once, and an undone or deleted expense is forgotten by itself.
- `MerchantMemory` (030) **stays the bank import's**. A remembered shop makes a bank row eligible for "Accept all suggestions"
  (040); teaching it new shops from typing would change what that button books. As before, a typed expense only refreshes a shop
  the memory already knows, and never its split. The form asks the memory only for a text no expense has.
- "Forget" under Learned shops therefore affects bank import only. The form changes its mind when another choice is saved, or the
  expense is deleted.
- An expense keeps its cents, not the preset. `split_of` finds the preset that gives the same cents. When none does, or when a few
  cents fit several percentages, the answer is null and the form **says** that it uses the category's split.
- The payer is never suggested. "All for Bea" is used only when the same person pays, because it means Bea.

## Which value wins

`lib/formLayers.ts` computes every field from layers: set by hand, the line, a copied expense, last time, the default. The order in
which things arrive cannot matter, so a slow answer never overwrites a choice. Save sends what is on the screen.

## The line asks

"7 days pass 20" has two possible amounts. The parser returns both and no amount; Save stays off until one is tapped. A currency
next to a number, or decimals on only one of them, settles it without a question.

## Not decided here

A retry after a lost answer can still save twice. That needs an id made on the device (ticket 073).
