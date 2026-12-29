---
id: 087
title: Two expenses typed offline — the second is sometimes missing
status: in-review
risk: risky
depends_on: [075]
pr: 130
---

## Goal
In the browser tests, two expenses typed without internet sometimes show "1 expense not sent" instead of 2. It also happens
on `develop` without 075 (1 of 20 runs), so it is in the released version. Find out whether the second one is late or lost.
A lost expense is the worst thing this app can do.

## Scope
1. Find the cause first and write it in the plan, with the order of events that leads to it. A longer wait in the test is
   not an answer.
2. Fix it in the code that stores or counts waiting expenses. Check the same pattern for editing and deleting a waiting
   expense, two open tabs, and closing the app right after Save.
3. Save says "saved" only after the expense is really stored on the device. If storing fails, the form stays open with
   what was typed.
4. If expenses could have been lost: say so in the REPORT, with which versions and what the user can check.

## Acceptance
- A test that forces the bad order every time: fails before the fix, passes after it (KEY).
- The original browser test passes 50 times in a row.
- Storage full or refused: a clear message, nothing typed is lost (test).
- All acceptance tests of 073 still pass.
