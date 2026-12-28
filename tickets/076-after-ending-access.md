---
id: 076
title: What is left after ending a person's access
status: in-review
risk: normal
depends_on: [077]
pr: 122
---

## Goal
067 ends a person's access and keeps their name (ADR 025). This covers what it leaves.

## Scope
- The name no longer gets a share of **new** equal splits, nor of recurring rules. Decide what happens to a rule they pay.
- Undo: the person gets their old name back, if they come back.
- Leaving a group yourself.

## Out of scope
- Changing or deleting old expenses. Balances stay as they are and are settled as today.

## Acceptance
- A new 50/50 expense after ending an access is split among the others only (pytest).
- Past expenses and balances are unchanged (pytest).
- After undo, the person sees the group under the old name, with the old balance (e2e).

## Operator decision (2026-12-28)
A recurring rule paid by the person whose access ended is paused, and the other members are told. Leaving a group with an open balance is allowed after a warning; the balance stays.
