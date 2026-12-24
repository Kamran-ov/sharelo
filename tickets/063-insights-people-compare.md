---
id: 063
title: Insights — compare people, and a person filter for the whole page
status: in-review
risk: normal
depends_on: [062]
pr: 99
---

## Goal
Insights answers "where did our money go" but not "who spent what". Two things are missing:
see the members of a group next to each other, and see everything about one person in one place.
Phone and desktop, for a single group and for Home.

## Definitions (use these words in the UI and in docs/api.md)
- **Spent** = the person's own share of expenses (sum of their splits). Default.
- **Paid** = the money that left the person's pocket (sum of their payer rows).
- Spent is divided into **Shared** (their share of expenses split with others) and **Personal**
  (expenses where they are the only one with a share).
- Settlements are never spending and are never counted.

## Scope
1. **Person filter** at the top of Insights, beside the period and the This group | Home switch:
   `Everyone | <member> | <member> …`. Choosing a person recalculates **every** card for that person's
   numbers: total, comparison with the previous period / last year, over time, Where it went and its
   level-2 drill-down, biggest changes, fixed vs flexible, top shops, trips, by day.
   - Budgets are set for the group: when a person is chosen, hide the budget card with one line saying why.
   - A second control **Spent | Paid** (default Spent) applies to the same cards.
   - The filter is in the URL, so back/refresh/share keeps it.
2. **Compare people** view, a tab in Insights (`Overview | Compare people`):
   - One summary per person: Spent, of which Shared and Personal, Paid, and % of the group total.
   - **Over time**: per month, one column per person side by side (by day for trips <= 60 days).
   - **By category**: per level-1 category, one bar per person on a common scale, sorted by total, with the
     difference shown. Click a category -> level 2, same layout.
   - **Biggest differences**: top 5 categories where the two people differ most, in money.
   - Switch **All spending | Personal only | Shared only**.
   - With more than two members: show everyone, plus a picker to compare any two.
   - Neutral wording: "Kami 120.00 more than Cami", never good/bad colours or judgement words.
3. **Click through**: any number opens the Expenses list filtered to the same person, period, category and
   Shared/Personal choice, and that list's total equals the number clicked. Add to the Expenses filters what
   is missing for this ("Share of <person>", "Shared | Personal") on phone and desktop.
4. **Colours**: one fixed colour per person from tokens, following the person and not the rank, the same in
   every chart, light and dark, readable for colour-blind users. A name or legend is always shown.
5. **Home**: people are matched by **profile**, not by name, so the same person in Life and in a trip is one
   person. Only groups the **viewer** is a member of and has linked are counted. Other members of a trip group
   who are not in the main group do not appear in Home.
6. Solo groups (036): no person filter and no Compare tab.
7. The plan says how this extends the existing analytics services and what happens to the "Who spent on what"
   card (051): replace it with a link to Compare people rather than keeping two versions of the same thing.

## Acceptance
- Sum of Spent over all members = the group total for the same period, to the cent, including uneven cents
  (pytest, KEY).
- Same expense set: Spent and Paid differ per person but have equal totals (pytest).
- Privacy KEY: a group that only the other person belongs to never changes the viewer's numbers and its name
  never appears in any response (pytest).
- A settlement changes no number on the page (pytest).
- A person called differently in two groups but with the same profile is one person in Home (pytest).
- Click a category bar of one person -> Expenses list total equals the bar (e2e, both viewports).
- Desktop numbers equal phone numbers for the same person and period (e2e).
- Query count does not grow with the number of members or expenses (pytest).
- Screenshots light/dark at 390x844 and 1440x900: Compare people (two members), group with more than two
  members, one person chosen on Overview, Personal only, empty state.
