---
id: 046
title: Splitwise API import page — paste your key, pick groups, import one by one
status: in-review
risk: risky
depends_on: [045]
pr: 62
---

## Goal
From the app, a user pastes their Splitwise API key, sees all their Splitwise groups, ticks the
ones to bring over, and imports them one at a time with exact data (the API keeps who paid for
every row, unlike the CSV). Each imported group is checked against Splitwise's own balances.

## Scope
- Key handling (security first):
  - The key is typed in the page and sent with each import request in a header; it is used
    only for that request, **never written to the database, logs, sessions, error reports or
    notifications**. The browser keeps it in memory only (not localStorage), gone on reload.
  - All calls to Splitwise go through the existing client from 019 (`importers/splitwise/client.py`),
    which tests stub. Clear errors for an invalid key (401) and rate limits (429, with retry-after
    shown).
  - Page text tells the user where to get the key (secure.splitwise.com/apps → register an app
    → API key) and that it is not stored.
- Flow (Settings → "Import from Splitwise", next to the CSV option from 035):
  1. **Connect**: paste key → "Fetch my groups" → list of Splitwise groups with name, members,
     number of expenses, date range, currency, and whether it was imported before (by
     Splitwise group id, from earlier import batches).
  2. **Choose**: tick groups; for each choose "new Sharelo group" (default; same name and
     currency; linked to the user's Home automatically per 006 unless it is Home itself) or
     "into existing group".
  3. **Per group, one by one**: match people (Splitwise users → members, or "add as new person"
     from 017; exact name matches pre-selected), then preview: counts (expenses, payments,
     personal, deleted skipped, unknown categories), first 20 rows, and the balances the import
     will produce next to Splitwise's current balances for that group — Import enabled only
     when they match.
  4. **Import** → ImportBatch, result, then the next ticked group. A group can be skipped.
     Summary at the end with links to each group.
- Reuses 019's mapper and dedupe (`source="splitwise"`, `external_id` = Splitwise id), so
  re-importing a group creates nothing new and the API and CSV routes never double-import the
  same Splitwise expense (the CSV ids differ: when a group was already imported via API, the CSV
  upload for that group warns and requires confirmation, and vice versa).
- Multi-currency groups: rows in other currencies keep original amount and get `rate_used`
  from our rates (flagged in the preview), as in 035.
- Works for guests? No — only signed-in profiles.

## Out of scope
- Splitwise OAuth login (key only for now), syncing continuously, importing friends'
  non-group expenses.

## Acceptance
- With the client stubbed by recorded fixtures (019's): fetch groups lists them; importing two
  groups creates two Sharelo groups linked to Home, balances equal Splitwise's per group (KEY
  test: wrong payer mapping makes the balance check fail and Import stays disabled — pair).
- The key never appears in the database, logs or error responses (test scans DB rows, captured
  logs and the response bodies for the key string after a full import and after a failed one).
- Invalid key → clear 401 message; 429 → message with retry time; nothing written.
- Re-import of the same group → 0 created; CSV upload of an API-imported group shows the
  warning.
- e2e (local, screenshots, Splitwise stubbed at the backend client): connect → choose → match →
  preview with matching balances → import → summary.

## Notes
- Decision (Kamran, 2026-12-05): both routes in the app — API (exact, recommended) and CSV
  (with the optional marker step from 045).
