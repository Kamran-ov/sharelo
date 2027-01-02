---
id: 061
title: Bank import — one payment paid from several balances (same bank row id on several lines)
status: done
risk: normal
depends_on: [060]
pr: https://github.com/Kamran-ov/sharelo/pull/93
---

## Goal
Found with a real Wise export (2026-12-12): Save is blocked with "reference 'CARD_TRANSACTION-…'
on lines 422, 423 …" because the same Bank row id appears on two lines. These are not duplicates:
Wise paid **one card payment from two balances** when the local-currency balance was too small, and
writes one line per balance, same ID, same time, same shop:

| ID | Source (paid from) | Target (shop got) |
|---|---|---|
| …9000000011 | 41,300 VND + 14.30 EUR (fee 0.09 EUR) | 41,300 + 438,700 = **480,000 VND** |
| …9000000012 | 24,500 VND + 0.35 EUR (fee 0.02) | 24,500 + 10,500 = **35,000 VND** |
| …9000000013 | 4,120.40 THB (fee 80.25 THB) + 2.15 EUR (fee 0.02) | 4,200.65 + 79.45 = **4,280.10 THB** |
| …9000000014 | 5.00 BGN + 3.50 EUR (fee 0.04) | 5.00 + 6.85 = **11.85 BGN** |

Any bank with multi-currency balances can do this, so the import must handle it for every format,
not just Wise.

## Scope
1. **Uniqueness**: within one file, lines sharing a Bank row id are allowed when they differ in
   currency or amount; they form one **payment group**. Truly identical lines (all mapped columns
   equal) are still reported as a problem. Duplicate detection on re-import (040) uses the group
   (id + parts), so importing the same file twice still flags everything as duplicate.
2. **Optional roles in the format** (060 wizard): "Shop amount" and "Shop currency" (Wise: Target
   amount / Target currency). One role per column as before. Help text explains they are used to
   merge payments paid from several balances.
3. **Review**: a payment group shows as **one row** "Paid from 2 balances" (expand to see the parts),
   merged by default:
   - amount in the group currency = sum of each part converted with that part's rate (fees
     included if Fee is mapped);
   - original amount/currency = the shop total when Shop amount/currency are mapped and all parts
     share the shop currency (e.g. 480,000 VND); otherwise the largest part's currency;
   - description/shop/category/hints from the first part.
   The user can **Split** the group back into separate rows before Import.
4. Format setting (default on): "Merge lines with the same id into one payment"; when off, parts
   import as separate expenses marked "part 1/2".
5. Error messages name the real problem when it is one (identical lines), otherwise no error.

## Acceptance
- Fixture (invented data) with the four cases above plus a truly identical duplicate line: Save works;
  review shows 4 merged rows + 1 problem for the identical line (pytest + vitest).
- Merged amounts: VND case = 14.39 EUR + 41,300 VND converted at that day's rate (+ fees), original
  480,000 VND (pytest, KEY: fails if only the first part is kept).
- Split in review → 2 expenses with the part amounts (e2e).
- Re-import of the fixture → all rows flagged duplicate (pytest).
- Merge off → parts imported separately, labelled part 1/2 (pytest).
- Screenshots light/dark, phone and desktop: merged row collapsed and expanded.
