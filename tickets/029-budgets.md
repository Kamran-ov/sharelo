---
id: 029
title: Monthly budgets per category with progress on Insights
status: in-review
risk: normal
depends_on: [027]
pr: 41
---

## Goal
We can set a monthly limit for any category (e.g. Groceries 400) and see at a glance how much
of it is used this month; the app warns at 80% and when over.

## Scope
- `Budget` model: group (Home), category (level 1 or 2), `amount_cents` per month,
  created_by, active. Unique (group, category). Spending counted the same way as Insights (our
  shares, Home + linked trips, converted; a level-1 budget includes its children).
- Service `budget_status(group, month)` → per budget: limit, spent, remaining, percent, state
  (`ok` < 80%, `warning` 80–100%, `over` > 100%), and projected end-of-month (same rule as 027).
- API: `GET/POST groups/{id}/budgets/`, `PATCH/DELETE .../{bid}/`, `GET .../budgets/status/?month=`.
- UI:
  - Insights month view: a "Budgets" card right below the hero (only when budgets exist): one
    row per budget with name, "312 / 400", a progress bar (tokens only; `warning` and `over`
    states use a status colour WITH an icon and the words "almost used" / "over by 23.10", never
    colour alone), and "on track to …" when projected over.
  - Settings → "Budgets": list, add (category picker + amount), edit, delete.
  - Category drill-down page shows its budget bar if it has one.
- Past months show budgets as they were (limit history: changes apply from the month they are
  made; store `valid_from` month).

## Out of scope
- Yearly budgets, rollover of unused amounts, per-person budgets, notifications (033 may use
  the status later).

## Acceptance
- Groceries budget 400, spent 312.80 → 78%, `ok`; add 10.00 → 80.7%, `warning`; spent 423.10
  → `over`, "over by 23.10" (KEY: state boundaries at exactly 80.00% and 100.00% tested on
  both sides).
- A level-1 budget counts its children; a trip expense in that category counts; a guest's share
  does not.
- Changing the limit in December does not change November's view.
- e2e (screenshots light + dark): create a budget in Settings; Insights shows the bar; over
  state shows icon and words.
- No colour literals (023 guard stays green).
