---
id: 088
title: Year in review — Share sometimes does nothing
status: in-review
risk: normal
depends_on: [087]
pr: 144
---

## Goal
Issue #138: on the desktop, clicking Share in Year in review sometimes leaves no share panel (5 of 40 runs). The trip summary
takes the same steps and passed 60 of 60. Find out why, and fix it where the fault is.

## Scope
1. Find the cause first: is the click lost, or does the panel close again? Compare with the trip summary. Write the order of
   events in the plan.
2. If the app is at fault, fix the app and check other buttons and panels with the same pattern.
3. If only the test is at fault, prove it: say why a person cannot hit it.

## Acceptance
- A test that forces the bad order every time: red before, green after (KEY).
- The original spec passes 100 times in a row with 2 workers. No longer wait and no retry was added.
