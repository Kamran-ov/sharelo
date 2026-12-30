---
id: 074
title: New major versions of the test and build tools
status: in-review
risk: normal
depends_on: [085]
pr: 142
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

## Operator decision (2026-12-28)
- Read the findings in issue #123 first; do not repeat those trials.
- Vite goes to 6.4.6, not 8. This changes the build of the shipped app, so the REPORT compares the built app before and
  after: size, offline use, installing, and all e2e tests.
- Try the override to a newer glob inside workbox-build. Keep it only if the build, the service worker and all tests are
  fine. If not, leave the 3 findings and name them. Do not go back to workbox-build 7.3.0: it changes shipped code.
- CI and `docs/testing.md` name the Node version that jsdom needs (22.22.2 or newer).
- Run every command separately and in the foreground, without `&`.
