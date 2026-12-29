---
id: 080
title: Look ahead — what is still to come this month, and where it will end
status: in-review
risk: normal
depends_on: [079]
pr: 135
---

## Goal
Insights looks back. This answers "what is still coming, and where will this month end?" Phone and desktop.

## Scope
1. A **Look ahead** card in Insights for the running month, for a group, for Home and for a chosen person (063):
   - **Spent so far**.
   - **Known, still to come**: each remaining date of recurring rules and tracked subscriptions (066), with name, date
     and amount.
   - **Everyday spending, estimated**: the usual spending of the last 3 full months without recurring items and
     without trips, for the days that are left.
   - **Expected end of month** = the three added up, shown as a range, with the usual month next to it.
2. It **replaces** the "On track for" projection (027). Two forecasts that disagree are worse than none.
3. **Nothing twice**: a recurring expense already recorded, already waiting in bank review, or already entered with a
   date in the future is not counted again as "still to come".
4. Budgets (071): for each budget of the month, whether the expected end is above it.
5. A list **Next 30 days** of known payments on the Recurring page, with a total.
6. Says plainly when it is a guess: "Estimated from October to December". With less than 2 full months of data: only the
   known part, no estimate.

## Acceptance
- A rule already recorded this month is not in "still to come"; the next one is (pytest, KEY).
- Expense entered with a future date: counted once (pytest, KEY).
- The three parts add up to the middle of the range, to the cent (pytest).
- A one-off large purchase in the last 3 months does not lift the daily estimate by its full amount; the plan states the
  rule used (pytest).
- Private personal budgets stay private (071) (pytest).
- Last day of the month and the first day: sensible numbers, no division by zero (pytest).
- Screenshots light/dark, both viewports: middle of the month, too little data, over budget.
