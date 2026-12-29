---
id: 081
title: Trip mode, part 1 — how much can we still spend today?
status: in-review
risk: normal
depends_on: [080]
pr: 136
---

## Goal
During a trip the question is not "how much this month" but "how much today". Phone first; desktop shows the same.

## Scope
1. A trip group (kind `trip`, 056) can have a **start date, end date and budget**, all optional and editable at any time.
   The budget is for the whole group or for one person, with the same privacy rules as 071.
2. **Today card** on top of the trip group while the trip runs:
   - "You can still spend **42** today": (budget - paid in advance - daily spending before today) / days left including
     today, minus what was spent today.
   - Average per day so far, days left, and whether the trip is ahead of or behind the budget.
   - Amounts in the group currency and, below it, in the currency used most in the last 3 days, at the latest rate.
3. **Paid in advance**: flights, accommodation and everything dated before the start do not count as daily spending. Decided
   by date and category, and can be changed per expense with "Count per day: yes/no". The card shows both totals.
4. "Today" is the day where the phone is, not the day of the server.
5. No budget set: the card shows average per day and total, and offers to set one.
6. Before the trip: days to go and what is already paid. After it: hidden (082 takes over).
7. Offline (073): last known numbers with "as of"; waiting expenses are named, not counted.

## Acceptance
- Fixture trip of 10 days: the figure for today is right on day 1, in the middle, on the last day, and after overspending,
  where it says how much is over instead of showing a negative allowance (pytest, KEY).
- A flight and a hotel do not change today's figure except through the money left (pytest, KEY).
- 23:30 in Rome is the next day in Bangkok: the phone's date decides (test).
- A private budget is not visible to another member (pytest).
- Without dates or budget nothing in existing trip groups changes (e2e).
- Screenshots light/dark, both viewports: running, overspent, no budget, before the trip.
