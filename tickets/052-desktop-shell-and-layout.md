---
id: 052
title: Desktop layout, part 1 — desktop shell, navigation and shared building blocks
status: in-review
risk: normal
depends_on: [051]
pr: 77
---

## Goal
Sharelo is built for the phone and works well there. On a PC it is the phone app stretched.
This ticket and 053–055 give it a real **desktop version**, designed for a big screen, mouse and
keyboard: sidebar navigation, data tables, side panels and dashboards. The phone version stays
exactly as it is. Both live side by side; the screen width decides which one is shown.

**This is NOT "put the same cards next to each other".** Wider cards, card grids or a centred
phone column on a big screen are a failed result. Each desktop screen is designed for the job
on a PC: see many rows at once, compare, sort, filter, edit in place, act on many items at once.

This ticket builds the frame and the shared parts. 053 (tables), 054 (Insights) and 055 (the
remaining screens) use them.

## Rules for 052–055
- Breakpoint: **desktop ≥ 1024 px wide**. Below that, the current phone layout, unchanged.
- Phone must not change: every existing e2e test at the phone size passes unchanged, and the
  committed phone screenshots differ by pixels only (no layout change). If a shared component
  has to change, prove it with the phone screenshots.
- Separate desktop components where the layout differs (`frontend/src/desktop/...`), sharing
  data hooks, API calls and logic with the phone pages. Move logic into shared hooks when
  needed; no copy-pasted business logic. No API changes unless a desktop screen truly needs one
  (say why in the plan).
- Same brand: tokens from `frontend/src/styles/tokens.css` (one token file, ticket 023). Add
  desktop tokens there (sidebar width, table row height, density) if needed; mirror to
  `docs/design/tokens.css`.
- Light and dark mode, as now.
- Keyboard first-class: everything reachable by Tab, visible focus, Esc closes panels/dialogs.

## Scope
1. **Desktop shell** (≥ 1024 px)
   - Left sidebar, fixed: logo; Home; list of the viewer's groups (main group first, solo
     groups marked); per group the sections (Expenses, Balances, Recurring, Insights, Import);
     Settings and account at the bottom. Collapsible to icons; state remembered per device.
   - Top bar: current group name and switcher, search (034 search, opens results in the main
     area), **"Add expense"** primary button, currency of the group.
   - Main area uses the full width with a sensible max (e.g. 1600 px), no phone column.
   - The phone bottom-nav is not shown on desktop.
2. **Shared desktop building blocks** (in `frontend/src/desktop/ui/`), each with vitest tests:
   - `DataTable`: sticky header, sortable columns, column alignment (amounts right-aligned,
     tabular numbers), row hover, row selection with checkboxes + "select all", a bulk-action
     bar that appears when rows are selected, keyboard row navigation (↑/↓, Enter opens),
     empty/loading/error states (038 rules), pagination or virtual scroll for 1,000+ rows.
   - Inline cell editing for text, amount, date, category (dropdown with search), with Enter to
     save, Esc to cancel, error shown on the cell.
   - `SidePanel`: opens from the right for details/edit/add, main list stays visible; Esc closes.
   - `FilterBar`: one row above a table: date range, category, member, search text, clear all.
   - Dialog for confirmations.
3. **Add / edit expense on desktop** opens in the SidePanel (not a full-screen sheet), with all
   fields visible at once (amount, currency, description, category, date, payer, split), and
   keyboard: `N` opens "Add expense" anywhere, Ctrl/Cmd+Enter saves.
4. **Keyboard shortcuts**: `N` add expense, `/` focus search, `G` then `E/B/I/R` go to
   Expenses/Balances/Insights/Recurring, `?` shows the shortcut list. Not active while typing in
   a field.
5. `docs/design/desktop.md`: the desktop design rules (grid, sidebar, density, table rules,
   panel rules, shortcuts) so 053–055 and future tickets follow them. Record the decision in an
   ADR (separate desktop components vs one responsive layout).

## Acceptance
- At 1440×900: sidebar, top bar, no bottom nav, no phone column (e2e).
- At 390×844: the phone layout, unchanged; all existing phone e2e tests pass unchanged (KEY:
  the test fails if the desktop shell is shown at phone width).
- Resizing across 1024 px switches layout without losing the current page.
- Add expense from the side panel with the keyboard only (N, fill, Ctrl+Enter) — e2e.
- DataTable: sort, select all + bulk bar, inline edit save/cancel, keyboard navigation — vitest.
- Screenshots (light/dark) at 1440×900: shell on Home, shell in a group, add-expense panel,
  shortcut list; and at 1280×800 one shell screenshot to show it fits.
