---
id: 089
title: CI stays far away from its 15-minute limit
status: in-review
risk: normal
depends_on: [090]
pr: 147
---

## Goal
The CI run comes close to the 15-minute limit, and every ticket adds tests. When it goes over, good work turns red. Raising
the limit is not a fix.

## Scope
1. Measure on CI, not on a laptop: time per job and step over the last 20 full runs, how it grew since ticket 060, the 50
   slowest backend tests with set-up time apart from test time, and the slowest frontend files.
2. Fix what is slow for no reason: data built again for each test, passwords hashed with the real hasher, real waiting,
   migrations run more than once, the same screen or API case checked in several places. Merging tests must not drop a case;
   list what was merged.
3. Then split the backend tests over parallel jobs by measured time, only if 2 is not enough. Jobs are billed as whole
   minutes: show time against billed minutes and choose the best balance.
4. A guard: CI fails with a clear message when one test is slower than an agreed time, and the summary of each run shows the
   total and the 10 slowest.

## Acceptance
- The slowest job takes at most 8 minutes in 5 runs in a row, and billed minutes per full run are not higher than before.
- Same number of test cases, or each difference named with the reason. All KEY tests are still there.
- A test that sleeps on purpose is caught by the guard (shown once).

## Operator note (2026-12-30)
Measured: 7,410 tests, backend job 12-14 minutes. Ticket 084 raised its limit from 15 to 25 minutes. When this ticket is done the limit is 15 again.
