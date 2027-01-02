---
id: 094
title: Pantry — what we have at home
status: in-review
risk: normal
depends_on: [093]
pr: 156
---

## Goal
Know what is at home with almost no typing. A pantry that is a chore is out of date within a week.

## Scope
1. **Pantry** next to the shopping list (same switch): name, optional amount and unit, place (fridge, freezer, cupboard),
   optional "best before" date.
2. Two ways in: **typing**, with the same input as 093, and **from the shopping list**: "Finish shopping" puts the ticked
   products into the pantry, with one screen to correct or leave out lines. Things like washing powder are marked
   "not food" once and remembered; they never go into the pantry.
3. Quick changes with one tap: **used up**, **half left**, **opened**. An amount is never required: "have it / little left /
   gone" is enough.
4. "Used up" offers to put the product on the shopping list. Products marked "always have" go there by themselves when gone.
5. **Use soon**: on top, products near their date. No date given: a typical time per section is used and shown as
   "estimate", and nothing is ever called spoiled or safe on the basis of it.
6. Once in a while "Still there?" shows at most 5 products not touched for long; one tap each. Can be switched off. No push
   notification in this ticket.
7. Same rules as 093 for two people, offline, access, export, backup and deletion.

## Acceptance
- Finish shopping twice, or on two phones at once: each product arrives in the pantry once (pytest, KEY).
- "Used up" on both phones puts the product on the list once (pytest).
- A "not food" product does not reach the pantry, also the next time (pytest).
- An estimated date is always labelled as an estimate (test).
- An outsider and a former member cannot read the pantry (pytest, KEY).
- Whole round on a phone: list, shop, finish, pantry, used up, back on the list (e2e).
- Screenshots light/dark, both viewports: empty, normal, use soon.
