---
id: 077
title: Frontend tests do not time out when the whole suite runs at once
status: in-review
risk: low
depends_on: [078]
pr: 121
---

## Goal
`make test` runs lint, backend and frontend at the same time. Testing Library waits one second for an element, and on four busy
cores that was once too short: in ticket 068 `notifications.test.tsx`, "enable on this device subscribes and posts the
subscription", failed in the combined run and passed alone and in CI. A red run that means nothing teaches people to ignore red runs.

## Scope
- A longer wait for every frontend test, set in one place (`asyncUtilTimeout` in `setupTests.ts`), with vitest's own time limit per
  test kept above it. A longer wait costs time only when a test fails.
- One sentence about it in `docs/testing.md`.

## Out of scope
- Retrying failed tests, or changing what a test checks.

## Acceptance
- `make test` is green three times in a row on four cores.
- A test whose element never appears still fails, and names the element (shown once).
