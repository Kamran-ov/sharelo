---
id: 057
title: Expenses — sort by any column, amount range and split type filters, edit every cell in place
status: in-review
risk: normal
depends_on: [056]
pr: 86
---

## Goal
Make the Expenses list a real working table: sort by anything, find big payments quickly, and
fix any field without opening a form. Desktop table (053) and phone list both get sort and the
new filters; in-place editing is desktop only (phone keeps tap → edit sheet).

## Scope
1. **Sort by every column**: date, description, category, paid by, amount (converted EUR/group
   currency), my share, split type, source. Click header toggles asc/desc; indicator shown;
   remembered per device. Phone: "Sort by" control in the filter sheet with the same options.
2. **Amount range filter**: min and max inputs (+ a range slider on desktop) whose bounds are the
   min/max of the rows matching the *other* active filters; empty = no limit. Works on the
   converted amount; the label says which currency. Example: "≥ 1000".
3. **Split type filter**: multi-select of equal / personal / full for other / percentage / exact /
   shares, plus "Payments (settlements)" if the list shows them.
4. **Edit in place (desktop)**: double-click (or Enter on a focused cell) edits description, date,
   category, amount, split type, notes; **Paid by** opens a dropdown of the group's members (single
   payer). For a multi-payer expense, or a split type needing numbers (percentage/exact/shares),
   the cell opens the side panel at that field instead. Enter saves, Esc cancels, error shown on the
   cell; balances refresh after save. Uses the existing PATCH API (census 039 rules); changing
   payer or split type recomputes payers/splits server-side exactly as the edit form does.
5. Totals row (053) follows all filters including the amount range.

## Acceptance
- Sort by amount and by paid by give the right order (vitest); sort survives a reload (e2e).
- Amount range: bounds come from the filtered rows; "min 1000" shows only rows ≥ 1000 in group
  currency (vitest, KEY: fails if the original-currency amount is used instead of converted).
- Split type filter combines with category and date (vitest).
- Desktop e2e: double-click amount → edit → Enter saves and the balance updates; change Paid by
  via dropdown → payers row changed (pytest checks payers/splits equal what the edit form produces
  for the same change).
- Phone: sort and the two new filters in the filter sheet (e2e at 390×844); no inline edit on phone.
- Screenshots light/dark: desktop table with amount range + split filter active, an open
  Paid-by dropdown; phone filter sheet.
