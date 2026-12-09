---
id: 054
title: Desktop layout, part 3 — Insights as a desktop dashboard
status: in-review
risk: normal
depends_on: [052]
pr: 79
---

## Goal
Insights on a PC is a dashboard laid out for a wide screen: key numbers on top, the main charts
large, details next to them, drill-down without leaving the page. Not the phone cards in a grid.
Uses the same API (022/027/051) and the same numbers as the phone. Phone unchanged (052 rules).

## Scope
1. Layout (≥ 1024 px), on a 12-column grid:
   - Top row: period picker (month / year / custom range, and This group | Home switch from 051),
     KPI strip: total spent, vs last period, vs same period last year, average per month (or per
     day for trips ≤ 60 days), budget used.
   - Main: a large **spending over time** chart (months, or days for trips) with hover tooltips
     and click-to-select a period; next to it **Where it went**: category breakdown (bar list or
     treemap) where clicking a level-1 category drills into level 2 **in a side panel** with that
     category's expenses as a table.
   - Second row: biggest changes vs last period, fixed vs flexible, budgets (030) with progress.
   - Third row: top shops / subscriptions (031), By day (051, trips), who spent on what (051).
2. Charts: follow one chart system (colours from tokens, light/dark, hover tooltip on every
   chart, a "show as table" toggle for each chart for accessibility). Use a library already in
   the project if there is one; otherwise propose one in the plan (small, maintained).
3. Clicking any number that comes from expenses opens the matching expenses (filtered table in
   the side panel or the Expenses page with the filter applied).
4. Empty, loading and error states per 038; "no main group" state per 051.

## Acceptance
- At 1440×900 the KPI strip, the over-time chart and Where it went are all visible without
  scrolling (e2e screenshot check + a DOM check that the three are in the first viewport).
- Numbers on desktop equal the phone numbers for the same group and period (e2e compares both
  viewports; KEY: fails if the desktop uses a different period default).
- Drill-down: click a category → side panel with level 2 and its expenses; totals match (e2e).
- "Show as table" for each chart (vitest).
- Screenshots light/dark at 1440×900: Home month, Home year, trip group with By day, drill-down
  panel open, empty state.
