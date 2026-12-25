---
id: 076
title: What is left after ending a person's access
status: draft
risk: normal
depends_on: [067]
pr:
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
