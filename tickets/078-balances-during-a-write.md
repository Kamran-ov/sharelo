---
id: 078
title: Balances do not fail while someone saves
status: in-review
risk: risky
depends_on: [069]
pr: 118
---

## Goal
`GET groups/{id}/balances/` adds up "paid" and "owed" with separate queries. When an expense is saved or deleted between two of
them, the sums do not match and the answer is 400 `balance_drift`, although nothing is wrong. Seen once in the browser tests of
069, right after an Undo. Found, not fixed there: it is money code outside that ticket.

## Scope
- All sums of one balance read see the same state of the database.
- The same for the other readers of these sums: the groups list (`nets_for_members`), the share summary and the backup figures.

## Out of scope
- Removing the `balance_drift` check. It must still catch real errors.

## Acceptance
- A write that commits between the queries of a read does not change that read (pytest with two connections, KEY).
- A real mismatch in the data still answers `balance_drift`.
- The number of queries does not grow.
