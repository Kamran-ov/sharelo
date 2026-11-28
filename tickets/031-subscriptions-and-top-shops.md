---
id: 031
title: Insights cards — subscriptions per year and top shops
status: in-review
risk: normal
depends_on: [027, 030]
pr: 43
---

## Goal
Two more Insights cards: what all recurring things cost us per year, and where (which shops)
the money goes.

## Scope
- Subscriptions card (Month and Year view): every active recurring rule of Home and linked
  groups with its yearly cost (monthly × 12, yearly × 1), our share only, sorted by cost;
  total per year and per month at the top. Tap → the rule in the Recurring page.
- Top shops card: top 5 merchants of the period by our share, using `merchant_key` (030) for
  bank-imported and manual expenses, display name = remembered description; count of visits;
  tap → expense list filtered to that merchant (uses 032's filter if present, else a simple
  merchant filter added here).
- API additions to the analytics endpoints (`subscriptions`, `top_merchants`), integer cents.
- Same card style and token rules as 027.

## Out of scope
- Detecting subscriptions automatically from bank rows (possible later).

## Acceptance
- Fixture: rent 950 monthly, Netflix 17.99 monthly, insurance 240 yearly, all 50/50 → card
  shows our shares 5,700 + 107.94 + 120 per year, total 5,927.94 (KEY: a paused rule must not
  count; test fails if it does).
- Top shops groups "ESSELUNGA SPA 4417" and "Esselunga 0921" as one shop.
- e2e screenshots of both cards, light and dark.
