---
id: 071
title: Budgets — per year, per person, and a warning in time
status: in-review
risk: normal
depends_on: [070]
pr: 112
---

## Goal
Budgets (029) are monthly and for the whole group. Some spending is yearly (travel, insurance), and some is personal.

## Scope
1. **Period** per budget: monthly (as now) or yearly. A yearly budget shows used, left, and whether spending is ahead
   of or behind the part of the year that has passed.
2. **For whom**: whole group (as now) or one person, using the 063 meaning of Spent (their share, shared + personal).
   Each person manages their own personal budgets. Other members of the group can see them only if the owner turns
   that on; off by default.
3. **Carry over** (monthly only, off by default): what is left or overspent moves to the next month. Shown as its own
   line, so the limit and the carried amount are never mixed up.
4. **Suggest a limit** from the average of the last 6 full months, shown with the months it is based on.
5. **Warnings** by push (033): at 80% and at 100%, once per budget and period. Importing old expenses into past
   periods sends nothing.
6. In Insights with a person chosen (063), show that person's visible budgets instead of the hidden budget card.
7. Existing budgets keep working unchanged.

## Acceptance
- Existing budgets: same numbers before and after the migration (pytest, KEY).
- A private personal budget never appears for another member, in the API or in notifications (pytest, KEY).
- Carry over across three months with one overspent month, to the cent (pytest).
- Large import of old rows sends no notification; crossing 80% and 100% in one step sends one, not two (pytest).
- Phone and desktop show the same numbers (e2e). Screenshots light/dark, both viewports.
