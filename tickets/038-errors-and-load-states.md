---
id: 038
title: No 500s for known cases, and "could not load" never shown as "nothing here"
status: in-review
risk: normal
depends_on: [036]
pr: 52
---

## Goal
Bad input, races and malformed ids return clear 4xx errors instead of 500, and every screen
shows loading, failure (with Retry) and empty as three different states. Source:
`docs/tabloto-review.md` Top 10 #5 and #6, bug classes 3, 4, 21, 22.

## Scope
Backend
- App-wide error handler (`accounts/api/errors.py`): `LedgerError` → 400 (as now),
  `IntegrityError` → 409 `conflict` (log the constraint name, never the values), `ValueError`
  from parse helpers → 400 `invalid_parameter` naming the parameter, malformed ids in URLs →
  404, `Http404`/`PermissionDenied` unchanged.
- Query-parameter parsers (`month`, `from`, `to`, `merchant`, `min_amount`, `max_amount`,
  `page`, `state`, `level`, `compare` …) go through one helper that raises the 400.
- Races: two simultaneous `stage_bank_file`, `create_budget` vs existing, ShopRule "one live
  per text", `claim_member` on the same member → one wins, the other gets 409, never 500.

Frontend
- One `<QueryState query empty={…}>` component in `components/ui.tsx`: loading skeleton,
  failure notice with Retry and `aria-live="polite"`, empty state, or children.
- Use it on every page/sheet that fetches data; first the four without an error branch:
  `InsightsCategory`, `Login`, `AccountSheet`, `GuestSignOutSheet`.
- Mutations: every submit handles failure (no `void submit()` without catch); optimistic
  updates roll back on error (pending expense row, settle Undo, Settings toggles); the button
  re-enables and the error shows next to it.

## Acceptance
- Parametrised backend test sends blank, garbage and partial values (`month=`, `from=2026`,
  `merchant=%`, `min_amount=abc`, `/expenses/not-a-number/`) to every route with query or path
  params → only 400/404, never 500 (KEY: a route-table test that fails when a new route is
  added without being listed).
- Race tests (threads + `transaction=True`) for the four cases above → exactly one success,
  the rest 409.
- vitest guard: fails any page using `useQuery` that renders an empty state from
  `length === 0` without an `isError` check.
- e2e (local): API stubbed to 500 on Insights category → failure notice with Retry, not
  "Nothing spent"; Retry after the stub is removed shows data. Screenshots.
