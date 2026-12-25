---
id: 074
title: New major versions of the test and build tools
status: draft
risk: normal
depends_on: [067]
pr:
---

## Goal
`npm audit` finds nothing in the tools that build and test the app. Nothing of this is shipped to users: the shipped
packages have 0 findings since 067.

## Scope
- vitest (5.x) and what comes with it (tinypool), jsdom (31.x), and whatever `npm audit` still lists.
- The pins and "Updating a dependency" in `docs/testing.md`.

## Out of scope
- Changes to the app or to what the tests check.

## Acceptance
- `npm audit` in `frontend/`: 0 findings, or each remaining one named with the reason.
- The same number of vitest and e2e tests as before, all green.
