---
id: 048
title: Hotfix — Splitwise API refuses our requests (urllib User-Agent), wrong error code shown
status: in-review
risk: normal
depends_on: [046]
pr: 67
---

## Goal
The Splitwise API import (046, and the 019 command) works against the real Splitwise API, and
any refusal from Splitwise is reported as what it is.

## Evidence (production server, 2026-12-05)
- The API import page showed `splitwise_group_not_found: Splitwise answered 403 get_current_user`
  with a valid key.
- Same key from the same server with curl: `get_current_user` → **200**.
- curl with `-A "python-requests/2.32.3"` → **200**; with `-A "Python-urllib/3.12"` → **403**.
- `importers/splitwise/client.py` uses `urllib.request` with its default User-Agent
  (`Python-urllib/3.x`), which Splitwise's edge blocks.

## Scope
- `client.py` sends an explicit `User-Agent: Sharelo/<version> (+<repo or app URL>)` on every
  request (version from the existing app version), plus `Accept: application/json`.
- Error mapping in the client and the import views:
  - 401 → `splitwise_key_invalid` ("Splitwise did not accept this API key").
  - 403 → `splitwise_forbidden` ("Splitwise refused the request (403)"), including the first
    120 characters of the response body in the server log only (never the key).
  - 404 on a group call → `splitwise_group_not_found`; never used for user/auth calls.
  - 429 → existing rate-limit handling.
- A test that fails if any outgoing Splitwise request carries a `Python-urllib` User-Agent or
  lacks one (inspect the prepared request in the stubbed transport).

## Out of scope
- Switching HTTP libraries.

## Acceptance
- Stubbed transport records the headers: User-Agent starts with `Sharelo/` on all calls (KEY:
  removing the header makes the test fail).
- 401 / 403 / 404 / 429 each map to the codes above; a 403 on `get_current_user` never shows
  `splitwise_group_not_found` (pair test).
- REPORT asks Kamran to verify on the server after release: the API import page fetches his
  groups.
