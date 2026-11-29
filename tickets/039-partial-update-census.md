---
id: 039
title: Partial updates never blank other fields; responses always carry what was saved
status: in-review
risk: normal
depends_on: [038]
pr: 53
---

## Goal
Editing one field never wipes another, and every save response contains the full saved object
so screens that re-read from the response stay correct. Source: `docs/tabloto-review.md`
Top 10 #7, bug classes 1 and 2.

## Scope
- Census test: for every PATCH/PUT route (expenses, recurring rules, budgets, shop rules,
  merchant memory, notification settings, category defaults, group settings, profile), send
  each writable field alone and assert (a) all other stored fields unchanged in the database
  and (b) the response body contains every field with the stored values.
- Registry: a test lists all body-taking routes from the URL conf and fails when one has no
  census entry.
- Fix every service that writes keys it was not given (`update_expense`, `update_rule`,
  `update_budget`, …) and every hand-built response dict that omits a stored field (balances,
  summary, analytics payloads where they echo inputs).
- Frontend sheets that re-seed from the save response (`ExpenseSheet`, `RuleSheet`, budget and
  notification settings) get a vitest proving a field not edited survives a save.

## Acceptance
- Census green for every route; KEY: plant a service that sets an omitted field to its default
  → census fails naming the route and field.
- Registry fails on a new route without an entry (red proof).
- vitest for the four sheets as above.
