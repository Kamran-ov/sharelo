# ADR 017 — Desktop layout as separate components

Status: accepted (ticket 052). Plan: `docs/specs/052.md`. Rules: `docs/design/desktop.md`.

## Context

Sharelo was built phone-first (480 px column). Tickets 052–055 add a desktop version for
≥ 1024 px with a sidebar, data tables, side panels and dashboards, while the phone version must
not change: every phone e2e test passes unchanged and the phone screenshots differ by pixels
only. Desktop screens differ from phone screens in **structure** (a table instead of a list of
cards, a side panel instead of a bottom sheet, every field at once instead of an "Advanced"
fold), not only in spacing.

## Decision

1. **Separate desktop components** in `frontend/src/desktop/` (frame, building blocks in
   `desktop/ui/`, later one component per screen), chosen by one switch,
   `desktop/useIsDesktop.ts` (`(min-width: 1024px)`). `App.tsx` keeps a single route tree; only
   the frame (and, from 053, the screen element) is chosen by the switch.
2. **Logic is shared, never copied.** Form state and request bodies live in hooks used by both
   layouts (052: `pages/expenseForm.ts:useExpenseForm`, `pages/useExpenseActions.ts`); business
   rules stay on the server and in `lib/`. The guard is
   `desktop/ExpensePanel.test.tsx:test_panel_sends_the_same_body_as_the_phone_sheet`, which
   drives both UIs with the same inputs for every split type, foreign currency, solo and edit and
   requires identical request bodies.
3. A phone page may learn about the desktop only to hand over to a desktop component (052:
   `Expenses.tsx` renders `ExpensePanel` instead of `ExpenseSheet` and no FAB at ≥ 1024 px);
   its phone markup is not edited for desktop layout.

## Rejected

- **One responsive layout per page** (`lg:` variants in the phone pages): every phone page would
  change, every desktop change would risk the phone, and a table vs a card list is not a
  breakpoint tweak.
- **A second app/route tree for desktop**: duplicated routing and guards (`RequireAccess`,
  group scoping), and a resize would lose the page.

## Consequences

- Two renderings of some screens to maintain; the shared hooks keep their behaviour identical.
- A resize across 1024 px re-mounts the frame: the URL (page, filters) is kept. ~~An open panel or
  sheet and its typed text are not.~~ Changed by ticket 088, see the addendum.
- Desktop tests stub `window.matchMedia` per test (`desktop/testing.ts`); without a stub every
  vitest renders the phone layout.

## Addendum (ticket 088): an open panel is not lost any more

Losing an open panel was accepted in 052. Issue #138 showed the price: a window made half a screen wide, a turned
tablet or Ctrl+P closed the panel and lost what was typed, and in tests a full-page picture did it at random.

**Decision:** while a panel, a sheet or something else that a swap would throw away is open, the layout does not
change. It is read again when the last one closes (`desktop/useIsDesktop.ts:useHoldLayout`). This is the rule 065 had for
its print view, for everything.

**Rejected:** waiting some milliseconds before a swap (hides the test's case, a person still loses the text); keeping
the state above the frame or in the URL (every form would need it, and typed text does not belong in a URL).

**Consequence:** below 1024 px the desktop frame can be on the screen as long as a panel is open. A hold that is never
released would freeze the layout silently, so each kind of holder has a test that it lets go.
