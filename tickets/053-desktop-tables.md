---
id: 053
title: Desktop layout, part 2 — tables for expenses, bank import review and Splitwise import
status: in-review
risk: normal
depends_on: [052]
pr: 78
---

## Goal
On a PC, the list screens are tables: one row per item, all fields side by side, edit in place,
act on many rows at once. No cards on desktop. Uses the 052 building blocks and follows
`docs/design/desktop.md`. Phone unchanged (052 rules).

## Scope
1. **Expenses** (group and Home): DataTable with columns Date, Description, Category (level 1 ›
   level 2), Paid by, Amount (+ currency), My share, Split, Source (manual/bank/Splitwise/
   recurring). FilterBar (date range, category, member, search). Inline edit of description,
   category, date, amount. Bulk: change category, delete (with confirm), move to another group
   if the app supports it. Click a row → SidePanel with full details and history. Totals row for
   the filtered rows.
2. **Bank import review** (020/021/040/042): the review step is ONE table: Date, Shop/text from
   the bank, Amount, suggested Category (merchant memory 2 levels, editable inline), Split /
   Personal, duplicate flag (040) with a link to the matching expense, Include ✓. Bulk: set
   category, mark personal/shared, include/exclude, accept all suggestions. Filter: only
   uncategorised, only duplicates, only new shops. Summary bar on top (rows, total, to import,
   duplicates). "Remember this shop" per row as in 021. Import button stays visible (sticky).
3. **Bank format wizard** (042) on desktop: file preview as a real table with the column mapping
   dropdowns above each column, not stacked fields.
4. **Splitwise CSV import** (035/045) and **Splitwise API import** (046/050/051): choose and match
   steps side by side where it helps (people on the left, accounts on the right); the preview as
   a table (Date, Description, Category, Amount, Currency, converted amount, each person's share,
   status: shared / personal / payment / converted / skipped with reason). Filter by status.
   Balance check (Splitwise vs import, per currency, and the 051 explanation rows) in a panel
   next to the table, not below it.
5. **Recurring** and **Subscriptions/shops** (014/031): tables with next date, amount, cadence,
   inline pause/edit.
6. **Balances / settle up**: a table of who owes whom per currency, with "Settle" opening the
   SidePanel.

## Acceptance
- Bank review of a 200-row fixture at 1440×900: all rows in one table, bulk-set category on 50
  selected rows, import → the expenses exist with that category (e2e). KEY: test fails if the
  review shows cards on desktop.
- Expenses table: sort by amount, filter by category, inline edit category → saved (e2e);
  totals row equals the sum of the filtered rows (vitest).
- Splitwise preview table with the real-format fixture (045): status filter works; balance panel
  shows equal EUR balances.
- Phone: all existing phone e2e tests pass unchanged.
- Screenshots light/dark at 1440×900 for each screen above.
