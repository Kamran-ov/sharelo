---
id: 093
title: Shared shopping list
status: in-review
risk: normal
depends_on: [092]
pr: 154
---

## Goal
First part of pantry and meals: one list two people use in the shop at the same time. Phone first.

## Scope
1. A group can switch on **Pantry & meals** in group settings; also offered on the create page (091) for every type except Trip.
   Off by default. When off, nothing in the group changes.
2. **Shopping list** in the group: name, optional amount and unit, optional note. Add by typing; suggestions come from what
   this group bought before. Typing "milk 2 l" fills name, amount and unit; the user sees and can change the result.
3. Same name and unit already on the list: the amount goes up instead of a second line, with Undo. Different units
   stay two lines; units are only added up inside one family (g/kg, ml/l, pieces).
4. Tick off with one thumb. Ticked lines move below with Undo, and disappear from view when the shopping is finished.
5. **Two phones at once**: changes of the other person appear without reloading the page, within about 10 seconds. Two people
   ticking the same line is one tick.
6. **Works offline** in the shop, using the queue and the safety of 073 and 087: nothing typed or ticked is lost.
7. Sections by kind (fruit & vegetables, dairy, and so on) from a built-in list; the group can change a product's section and the
   app remembers it.
8. "Finish shopping" can open a new expense with the group's grocery category filled in. Never saves one by itself.
9. Same access rules as the group. Included in the account export (043), the backup check (068) and account deletion.

## Acceptance
- Two browsers: one adds, ticks and removes; the other shows it (e2e).
- Offline: 3 lines ticked and 1 added, app closed and opened, then online: all four arrive once (e2e, KEY).
- "500 g" plus "1 kg" is 1.5 kg; "2 pieces" plus "1 kg" stays two lines (test).
- An outsider and a former member cannot read or change the list (pytest, KEY).
- Groups without the switch look exactly as before (e2e).
- Screenshots light/dark, both viewports: empty, in use, finished.
