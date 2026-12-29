---
id: 082
title: Trip mode, part 2 — close a trip with a summary
status: in-review
risk: normal
depends_on: [081]
pr: 137
---

## Goal
When a trip ends, see what it cost, settle, and put it away.

## Scope
1. From the day after the end date, the group shows **Trip finished**: Summary, Settle up, and "Add missing expenses". Without
   an end date: offered when 14 days pass without a new expense. Can be dismissed.
2. **Summary page**: total, per day, per person per day, paid in advance and on the spot (081), by category, by person (063),
   the most expensive day, the five biggest expenses, planned against spent.
3. **Compare trips**: a table of the viewer's trips with days, people, total, and cost per person per day, sortable. Only
   trips the viewer belongs to.
4. **Share** as image or PDF, with the "hide amounts" choice of 065. Names of other people can be hidden too.
5. A finished and settled trip moves to Settled in the groups list (056). A late expense brings it back and updates the
   summary.
6. All numbers come from the existing analytics; no second calculation.

## Acceptance
- Summary numbers equal the group's Insights for the same dates (pytest + e2e, KEY).
- Per person per day uses the people and days of that trip, days counted inclusive (pytest).
- A person who only took part in some expenses: the plan states how they count, and the page says so.
- Hidden amounts and hidden names appear nowhere in the exported file (e2e, KEY).
- Trips of others never appear in Compare trips (pytest).
- Screenshots light/dark, both viewports.
