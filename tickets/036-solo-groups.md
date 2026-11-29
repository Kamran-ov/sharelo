---
id: 036
title: Solo groups — a one-person group works as a personal spending tracker
status: in-review
risk: normal
depends_on: [035]
pr: 50
---

## Goal
A group with only one person is a personal tracker, not a split: no "who paid", no "who it's
for", no balances, no settle-up. Adding an expense is amount, description, category, date.
Insights speak about "my spending". When a second person is added later, the group becomes a
normal shared group and past expenses stay personal.

## Scope
- Definition: a group is *solo* when it has exactly one member (placeholders from 017 count as
  members). Computed, never stored: `is_solo` on the group API (list and detail).
- Backend
  - Creating an expense in a solo group needs no payer/split input: payer = the only member,
    one split owed = amount, `split_type="personal"`. Any other split body → 400
    `solo_group_no_split`.
  - Balances, settlements, move-to-home and share-summary endpoints on a solo group → 400
    `solo_group` (except GET balances, which returns an empty, valid result).
  - Recurring rules in a solo group: payer and split fixed as above; the form fields are not
    required.
  - Bank import review (021/030) in a solo group: decisions are "Add" (= personal expense) or
    "Skip"; no Shared option.
  - Splitwise CSV import (035) with a single person column works and creates personal expenses.
- Frontend
  - Add/edit sheet in a solo group: hides "Who paid", "Who it's for" and the exact-amounts part
    of Advanced (foreign currency stays).
  - Bottom nav in a solo group: Expenses, Insights, Recurring, Settings (no Balances).
  - Expense rows: no "you lent / you owe / personal" label; just the amount.
  - Expenses hero card: "Spent this month" total instead of a balance.
  - Settings: no share-summary button; "Add person" stays, with a note that the group becomes
    shared and past expenses remain yours.
  - Groups list: a small "just you" tag on solo groups.
  - Group creation: option "Just me (personal tracker)" next to the normal flow.
- Insights in a solo group: wording "My spending" instead of "our shares"; no per-person
  anything; all other cards work. Home Insights: a solo group linked to Home counts like any
  linked group (it is the owner's spending); the existing link toggle (006) lets Kamran keep
  a solo group out of Home.
- Becoming shared: when a second member is added, `is_solo` turns false; existing expenses
  keep their personal split; new expenses use normal presets.

## Out of scope
- Converting old personal expenses into shared ones, multi-person "private" expenses inside a
  shared group (already covered by the "Only me" preset).

## Acceptance
- Solo group: POST expense with only amount/description/category/date → 201, personal split
  to the only member; with a split body → 400 `solo_group_no_split` (KEY pair).
- GET balances in a solo group → empty result; POST settlement → 400 `solo_group`.
- Adding a second member: earlier expenses unchanged (still personal), next expense can be
  50/50; `is_solo` false.
- Home Insights include a linked solo group's spending; unlinking removes exactly that amount.
- e2e (local, phone screenshots): create "Just me" group, add expense with four fields only,
  nav without Balances, Insights says "My spending", add a person → Balances tab appears.
- No colour literals; no horizontal scroll at 390 px.

## Notes
- Decision (Kamran, 2026-11-29): personal one-person groups must not show anything about
  paying for or splitting with others; Insights adapt where needed.
