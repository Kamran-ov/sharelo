---
id: 059
title: Desktop fixes — resizable sidebar, one search box, sign out in the sidebar
status: in-review
risk: low
depends_on: [058]
pr: 88
---

## Goal
Three desktop annoyances found in use. Phone unchanged.

## Scope
1. **Resizable sidebar**: drag handle on its right edge; min ~200 px, max ~480 px; width remembered
   per device; double-click the handle resets. Long group names: no cut-off at max width where
   possible, otherwise ellipsis with the full name as a tooltip. Collapsed-to-icons mode (052) still
   works.
2. **One search box**: today the top bar search and the Expenses filter-row search both exist.
   Keep one: on the Expenses page the top-bar search *is* the table's text filter (same state,
   shown as a chip in the filter row, cleared by "Clear all"); on other pages the top-bar search
   searches all expenses (034). Remove the separate Search field from the filter row. `/` focuses
   the one box.
3. **Sign out** in the sidebar's bottom account area (name, Settings, Sign out), on every page;
   remove the Sign out button from the Home header next to "New group". Sign out still goes
   through `lib/push.ts:signOut` (055).

## Acceptance
- Drag sidebar to 400 px → reload → still 400 px; long name fully visible at 400 px (e2e).
- Expenses page has exactly one search input; typing filters the table; Clear all empties it
  (e2e, KEY: fails if two search inputs exist on the Expenses page at 1440 px).
- Sign out reachable from the sidebar on Expenses, Insights and Settings pages (e2e).
- Screenshots light/dark at 1440×900: wide sidebar, Expenses with the single search, sidebar
  account menu.
