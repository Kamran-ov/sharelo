# ADR 021 — Home belongs to its viewer; Paid is its own measure

Status: accepted (ticket 063).

## Context

Home was a property of the main group: the group's own expenses plus every trip that any household
member had linked. A trip only one partner was in therefore changed the other partner's totals, and
its name showed in their Insights, search and subscriptions. Ticket 063 also needs what each person
paid, and to tell Personal from Shared.

## Decision

1. **A linked group counts only when the viewer is a member of it and has it actively linked.** Within
   it a household profile still counts by their own link (006, 016). `viewer` is a required argument of
   every Home read (`home.*`, `insights.Scope(home=True)`, `search.home_search`,
   `budgets.budget_status`), so a caller cannot forget it.
2. **Budgets and push messages follow.** A budget's "spent" is the viewer's, because it must equal the
   bar in their Insights (029). Partners who linked different groups can see different "spent" amounts
   against the same household limit. The weekly summary and budget alerts are built per person.
3. **Paid is a separate measure.** "Spending" stays the owed share. Paid sums payer rows and is
   always labelled Paid.
4. **Personal is computed**: exactly one member has a share > 0. `split_type` is not used.
5. **Personal and Shared are separate conversion cells** in Home: (date, member, category, kind). So
   Shared + Personal = Spent to the cent, and a list filtered by kind equals its number.

## Consequences

- After the deploy a Home total drops by the partner's share of groups the viewer is not in.
- A Home or budget figure can move by one cent for a day on which one person has both a personal and a
  shared expense in the same category of a foreign trip. Example (test fixture): 1,040 + 1,040
  JPY-cents at 160 were 13 as one cell and are 6 + 6 = 12 as two.
- A new Home route must be added to `tests/test_home_privacy.py`; its table is checked against the
  API schema.
