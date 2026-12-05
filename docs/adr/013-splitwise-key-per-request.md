# ADR 013 — The Splitwise API key is sent per request and never stored

Ticket 046, 2026-12-05. Status: accepted.

## Context

The Splitwise API import page needs the user's Splitwise API key. The key gives full read and
write access to that person's Splitwise account, so if it leaked, every Splitwise group they are
in would be exposed. Sharelo runs on one small server, with no secret store and no key-rotation
process.

## Decision

- The browser keeps the key in the page's component state only. It never goes to
  `localStorage`, `sessionStorage`, a TanStack Query key or cache, a URL, or the console, and a
  reload forgets it. Guard: `frontend/guard/splitwise-key.test.ts`.
- The key travels only in the `X-Splitwise-Key` header of four POST routes
  (`/api/splitwise/{groups,stats,preview,import}/`). It is never sent in a GET, a query string or
  a body.
- The view builds one `SplitwiseClient` for that request (`importers/splitwise/client.py:
  client_for`) and then drops it. The client's `repr` hides the key. Its errors carry
  `<status> <path>` only, and they are raised `from None`, so no chained traceback holds the
  request. Django's error reporter masks `HTTP_X_SPLITWISE_KEY`, because the name matches
  `KEY`.
- Nothing is written anywhere: no model field, session key, log line, job run or notification.
  `tests/test_importers_splitwise_api_import.py` scans every text column, the decoded sessions,
  the captured logs (at DEBUG) and every response after a full import and after a failed one.
- Since the key is not kept, the import fetches Splitwise again. It does that **before** any
  transaction opens (plan 046 §4).

## Consequences

- The user pastes the key once per visit. That is acceptable for a one-off import.
- A continuous sync would need a stored key. It would need its own decision (encryption at rest,
  revocation) and is out of scope.
- The `import_splitwise` and `check_splitwise` commands still read `SPLITWISE_API_KEY` from the
  environment of the person running them on the server. They are unchanged.
