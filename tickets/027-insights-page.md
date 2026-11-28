---
id: 027
title: Insights page — where did our money go (month, year, category, trips)
status: in-review
risk: normal
depends_on: [022, 023]
pr: 38
---

## Goal
A new "Insights" tab answers "where did our money go this month / this year" for Home plus
linked trips, exactly as in the approved boards `docs/design/screens/InsightsMonth.dc.html`,
`InsightsYear.dc.html` and `InsightsCategory.dc.html`. Who paid stays in Balances.

## Scope
Backend (extend the 022 analytics API; services stay in `ledger/services/`, views thin):
- Existing endpoints already give totals by category (level 1/2), by month and trip rows.
  Add, for the caller's Home (and for any single group):
  - `compare=prev|last_year`: the same totals for the previous period or the same period one
    year earlier, plus the difference per category.
  - `fixed_flexible`: split of the period total into expenses created by a recurring rule
    (`recurring_rule` not null) and the rest.
  - `projection` (current month or year only): `total / days_elapsed * days_in_period`,
    integer cents, rounded half-even, null for past periods.
  - `years`: yearly totals for every year with data (the 5-year Splitwise history included).
  - `trips`: per linked trip in the period: total in Home currency, first and last expense
    date, number of days (inclusive), per-day amount.
  - `home/analytics/trip/{group_id}/` (exists, 008/022) is the trip drill-down.
- All amounts integer cents; conversions via existing `rates.convert` at expense date.

Frontend:
- Bottom nav gets a 5th tab "Insights" between Balances and Recurring (icon as in the boards).
- `/insights` page (Home): Month | Year switch, period navigation ‹ ›, hero total, comparison
  chips "vs last month | vs <month> <year-1>" (Year view: "vs last year"), remembered per
  device (localStorage, wrapped in try/catch).
- Cards in this order: On track for (current period only), Where it went (ranked horizontal
  bars, one hue, trips as one line with a "trip" tag; switch one line | spread), Fixed vs
  flexible, Biggest changes (top 3 absolute changes vs the chosen comparison), Last 6 months
  (Month view) or Month by month (Year view), Year over year, Trips this year.
- Tap a level-1 bar → `/insights/category/:id` (level-2 bars, its 6-month trend, biggest
  expenses of the period). Tap a trip → trip breakdown (same layout, categories of that trip).
- Charts are plain HTML/CSS (no chart library): bar lengths from the API numbers, current
  period dark (`--brand-primary`), past periods `--brand-highlight`, all colours from tokens.
- Add the three Insights boards to the files table in `docs/design/README.md`.
- Empty states: no data in period → "Nothing spent in <period> yet."
- Each bar and column has an accessible label "<name>: <amount>"; a "Show as table" link on
  each chart card renders the same numbers as a table.

## Out of scope
- Budgets (later ticket), shops/merchants card, subscriptions card, per-person views,
  export.

## Acceptance
- Backend: on a fixture spanning two years, compare=prev and compare=last_year return the
  expected differences; fixed_flexible sums to the total (KEY test: an expense with a recurring
  rule counted as flexible must fail it); projection on day 28 of a 30-day month equals
  `total/28*30` rounded half-even and is null for a past month; trips per-day uses inclusive
  days; guests and unlinked groups excluded (reuse 008 fixtures).
- Query count bounded per endpoint (asserted).
- e2e (screenshots light + dark, 390×844, full-page for the month view): month view with all
  cards; switch to "vs <month> last year" changes the subtitle and Biggest changes; Year view;
  tap Food and drink → level-2 screen; tap a trip → trip breakdown; empty month.
- Screens match the boards (REPORT puts each screenshot next to its board name and lists
  differences). Token guard from 023 stays green (no colour literals).
- No horizontal scroll at 390 px.

## Notes
- Decisions (Kamran, 2026-11-28): bars not pies; level-1 → level-2 drill-down; comparison is a
  switch; tab named "Insights"; cards A (fixed vs flexible), B (biggest changes), C (on track),
  D (year over year), G (trips). Shops, subscriptions and budgets later.
