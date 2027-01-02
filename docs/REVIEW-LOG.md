# Review log

One entry per review verdict, newest last. The Reviewer reads this first on every run.


- Ticket 000 — plan review, head 13bff39
- Verdict: REVISE (two items: `DATABASE_URL` must survive the setup script being executed rather than sourced; key-test red proof must reach the vendor assertion, not the parser refusal)
- Worth remembering: a setup script's `export` never reaches the session shell, so anything the cloud session needs must have a Makefile default or live in a file, not only in an exported variable. Also: this routine runs under the PR author's account, so GitHub refuses request-changes/approve; verdicts arrive as COMMENT reviews whose body starts with REVISE / ACCEPT.

- Ticket 000 — plan review, head 54bd81a
- Verdict: ACCEPT PLAN (previous REVISE items closed: setup script run not sourced with a Makefile `DATABASE_URL` default; key-test red proof reaches the vendor assertion and a refused connection; settings.json wording matches develop)
- Worth remembering: a key-test red proof must fail on the property's own assertion, not on an earlier guard (parser refusal, collection error); when a guard sits in front of the property, temporarily lift the guard for the proof and restore it, and say so in the REPORT.

- Ticket 000 — result review, head 0149c58
- Verdict: ACCEPT — merge (all plan-named tests listed with run summaries; key-test proof reaches the vendor assertion and a refused connection, restored to green; CI green on head; Docker paths unverified in the cloud and accepted as documentation-only for this ticket)
- Worth remembering: a REPORT passes when each claim carries its own evidence (command, the failing line with file:line, the restore check, the green summary) rather than a narrative; "not verified" is acceptable only when the ticket's Acceptance asks for documentation, not execution, of that path.

- Ticket 001 — plan review, head 2a9eeed
- Verdict: REVISE (two items: KEY atomicity test needs `transaction=True, serialized_rollback=True` so the red proof fails on the row-count assertion rather than on an aborted transaction; `IntegrityError` → `duplicate_external_id` translation must match the constraint name, not catch every `IntegrityError`). Decided: category depth guard in `save()`/`clean()` is a structural invariant, accepted as the one exception to rule 8; `IntegerField` cents, `currency_mismatch` in the service, unique `(source, external_id)` on `Settlement`, and the `RecurringRule` stub are all accepted.
- Worth remembering: a test that must observe rows left behind by a failed write cannot run inside the default test transaction (Postgres aborts it on the first error); mark it `transaction=True`, and add `serialized_rollback=True` or the teardown flush wipes data-migration rows for every later test.

- Ticket 001 — plan review, head 99ae72f
- Verdict: ACCEPT PLAN (previous REVISE items closed: KEY atomicity test and the update test run `transaction=True, serialized_rollback=True` with the reasons stated and the proof strips every atomic wrapper; `duplicate_external_id` is raised only for constraint `uniq_expense_source_external_id` via `diag.constraint_name`, the KEY test asserts the raw `IntegrityError`; depth walk bounded, `nulls_distinct=False` on Category, second delete keeps `deleted_at`)
- Worth remembering: any test that provokes a DB `IntegrityError` and then keeps querying under the default `django_db` mark must wrap each failing write in its own `transaction.atomic()` savepoint, or the next statement fails with `InternalError: current transaction is aborted` and the test goes red on an error rather than the property.

- Ticket 001 — result review, head 471f5d1
- Verdict: ACCEPT — merge (all fifteen plan-named tests listed and green, `36 passed`; KEY proof strips both `atomic()` wrappers and fails on the `== 0` row-count line at `test_ledger_expenses.py:132`, restored to green with clean status; second money-guard proof present; production-check numbers all match the plan; CI green on head; Docker path unverified in the cloud and accepted as for 000)
- Worth remembering: a one-line "stricter-simpler" replacement of a planned guard (here: parent-must-be-a-root instead of a bounded walk) is acceptable in a REPORT when it is called out and every case the plan's test names still holds; a tree-depth guard in `save()` only ever sees the row being saved, so re-parenting a node that already has children is a gap for whichever ticket adds category editing.

- Ticket 002 — plan review, head 4e0be97
- Verdict: ACCEPT PLAN (all Scope and Acceptance lines mapped to named tests with passing twins; KEY test `test_every_split_sums_to_total` fails on its own sum assertion when the leftover loop is removed; decided: percentages are integer basis points summing to exactly 10000, no parent-category fallback in `default_split_for`, `full_for_other` infers the other member only with two members)
- Worth remembering: when a money input arrives as "percent with 2 decimals", store and compute it as integer basis points (5000 = 50.00%) and convert at the API boundary once; a tolerance like ±0.005 in a ticket is a sign the input was imagined as decimal and should be re-read as an exact integer equality.

- Ticket 003 — plan review, head ddf3688
- Verdict: REVISE (two items: KEY `test_nets_sum_to_zero` red proof must name a mutation that keeps the sum at 0 but breaks the hand-computed numbers, so the red falls on the test's assertion and not on the service's `balance_drift` guard; the `balance_drift` refusal in both `simplify_debts` and `net_balances` needs a failing test each, paired with the existing passing cases). Decided: all members listed with 0, overpaying settlements allowed, drift raised not returned — all accepted as assumed.
- Worth remembering: when a service guards an invariant by raising (here: nets must sum to 0), a test named for that invariant can never see it violated — only the exception — so its KEY red proof must break a *different* observable (the numbers) while keeping the guard satisfied, and the guard itself needs its own refusal test that bypasses the service to provoke it.

- Ticket 003 — plan review, head 5423bfe
- Verdict: ACCEPT PLAN (previous REVISE items closed: KEY `test_nets_match_hand_computed_values` red proof reverses the settlement on both sides so the sum stays 0 and the dict equality is the red line; `balance_drift` refused in a pure `simplify_debts` case and a DB-bypass `ExpenseSplit.update` case, each with a passing twin; explicit `if`/`raise` guard; grep test also fails on `round(` and ` / `)
- Worth remembering: a source-grep money-trap test (` / `, `round(`) matches prose in docstrings and comments as readily as code, so the module's docstring must be written around it; the fix is the wording, never an exemption in the test.

- Ticket 003 — result review, head d1438a3
- Verdict: ACCEPT — merge (all sixteen plan-named tests listed and green, `68 passed`; KEY proof reverses the settlement on both sides and fails on the dict equality at `test_ledger_balances.py:73` with `test_nets_sum_to_zero` green in the same run, restored to clean status; DB-bypass drift asserts `code == "balance_drift"`; `test_deleted_expense_excluded` folded into the edit-and-delete test, called out, property still guarded; CI green on head)
- Worth remembering: a red proof's numbers can be audited without running anything — the difference between the expected dict and the failing dict must be exactly what the named mutation produces (here ±2×settlement on the two parties and 0 elsewhere); a REPORT whose numbers do not match its stated mutation is describing a run it did not do.

- Ticket 004 — plan review, head 9550045
- Verdict: REVISE (three items: KEY red proof must name a mutation that returns a wrong number, e.g. rate forced to 1 → `amount_cents` 6000 ≠ 5455, not a removed hook that raises before the assertion; `create_expense` must refuse an explicit `amount_cents` that is not `original_amount_cents × rate_used` under `ROUND_HALF_EVEN`, with a failing and a passing test; the daily/90d/hist file selection by `--since` is stated contradictorily and must be one mapping with a test of which file a 30-day and a 400-day `since` request). Decided: conversion lives in `create_expense_from_preset` plus an exported helper, `rate_used` is group units per 1 original unit, `since=None` and XML-not-zip accepted.
- Worth remembering: when a service derives one stored field from two others (here `amount_cents` from `original_amount_cents` × `rate_used`), every entry point that accepts all three explicitly must refuse an inconsistent triple, or the derivation rule is only true for callers who happened to use the helper.

- Ticket 004 — plan review, head 9a770f3
- Verdict: ACCEPT PLAN (previous REVISE items closed: KEY red proof forces the looked-up rate to `Decimal(1)` so the call succeeds and the red is the `amount_cents == 5455` assertion with 6000 observed; `create_expense`/`update_expense` refuse an inconsistent `amount_cents`/`original_amount_cents`/`rate_used` triple with `rate_mismatch`, failing test plus passing twins; `_ecb_url` is one mapping with 30/400/90/91-day cases; daily fixture carries one date). Watch: quantize the supplied `rate_used` to 8 dp before the mismatch check so the stored rate is the one validated.
- Worth remembering: a KEY red mutation must keep every guard the service applies on the way to the assertion satisfied — when the service now validates a derived triple (amount = original × rate), the mutation has to corrupt the shared input (the rate) rather than one of the derived outputs, or the guard fires first and the red lands on the wrong line.

- Ticket 004 — result review, head c6f3fcb
- Verdict: ACCEPT — merge (all plan-named tests listed and green, `87 passed`; KEY proof forces the looked-up rate to `Decimal(1)` and fails on `assert 6000 == 5455` at `test_ledger_rates.py:54` with the same-currency twin green in the same run, restore covered by green CI on the head; `rate_mismatch` compares against the 8-dp stored rate, pinned by 5 × 0.500000004 → 3 vs 2; rule-6 re-aim of the currency test called out with its property intact; migration 0004 instead of 0003; live ECB fetch unverified and accepted as stubbed-by-plan)
- Worth remembering: when a derived field must be reproducible from stored inputs, the consistency check has to run on the inputs *as they will be stored* (quantized), not as supplied — a 9-dp rate that passes the check unquantized and is then saved at 8 dp is drift the guard was built to prevent; pin it with a number that rounds differently on each side of the quantization.

- Ticket 005 — plan review, head 59b582a
- Verdict: REVISE (two items: KEY red proof must name a concrete mutation with the wrong numbers it produces, and the personal-expense test cannot distinguish owed from paid because payer and ower coincide — the 50/50 case is the one that can; `spending_by_category` must state what an expense with no category does, since `Coalesce(parent_id, category_id)` on NULL silently yields a `None` bucket). Decided: `level` on `spending_by_member_and_category` default 1, zero-spend members listed, guests counted per group, `date_from > date_to` → empty — all accepted as assumed.
- Worth remembering: a KEY test built on the case where two candidate definitions coincide (personal: paid == owed for the same person) can never tell them apart; pick the case where the definitions diverge (50/50 paid by one) as the KEY and keep the coinciding case as the twin with its own, different mutation.

- Ticket 005 — plan review, head 7adbf4a
- Verdict: ACCEPT PLAN (previous REVISE items closed: KEY `test_equal_expense_counts_by_share_not_by_payer` with mutation "aggregate paid by payer" → `{A: 5000, B: 0}`, personal test as twin with mutation "exclude personal" → `{A: 0, B: 0}`; `Expense.category` non-null FK stated with file, `test_category_totals_sum_to_member_totals` added; exactly one query per function with `spending_by_member` aggregating from `Member` via a filtered `Sum`; `member=m` keeps the outer key). Watch: date-range and `deleted_at` conditions must sit inside the aggregate's `filter=Q(...)`, not on the `Member` queryset, or zero-spend members drop out.
- Worth remembering: "every member listed, 0 if none, in one query" means aggregating from the parent table with a filtered `Sum` over the child relation; the moment a child-table condition moves into `.filter()` on the parent queryset the LEFT JOIN turns INNER and the zero rows vanish without an error — a test with a zero-spend member and a many-expense fixture is the only thing that sees it.

- Ticket 005 — result review, head afa4a6f
- Verdict: REVISE (two items: the REPORT names no plan test, only a file and `24 passed`, so the nineteen plan-named tests, the 1-and-many one-query cases and the no-float scan are unproven; the KEY/twin red proofs carry the right numbers — `{1: 5000, 2: 0}` and `{1: 0, 2: 0}` — but no command, no `file:line`, and a restore stated in words. Accepted: correlated subquery instead of `Member`-side filtered `Sum` because `related_name="+"` leaves no reverse relation, called out and still one statement; CI green on head.)
- Worth remembering: red-proof numbers that match the stated mutation show *a* run happened, not that it ran against this head — the command and the `file:line` of the failing assertion are what make a proof auditable against the diff, and a pass count without test names cannot show that the plan's tests are the ones that passed.

- Ticket 005 — result review, head 1453127
- Verdict: ACCEPT — merge (all plan-named tests listed from `pytest -v` and green, `24 passed` in the file and `111 passed` for the suite; KEY proof fails on the dict equality at `test_ledger_analytics.py:46` with `{1: 5000, 2: 0}` against `{1: 2500, 2: 2500}`, twin at `:52` with `{1: 0, 2: 0}` against `{1: 3000, 2: 0}` keeping the zero-spend member; restore shown with clean status and green rerun; correlated subquery instead of `Member`-side filtered `Sum` accepted because `related_name="+"` leaves no reverse relation; `test_root_category_expense_stays_under_itself_at_level1` stands where the plan wrote `test_level2_keeps_children_separate`, property still guarded by the sum-of-children test; CI green on afa4a6f with only `docs/REVIEW-LOG.md` changed since)
- Worth remembering: a plan line that names a test and then describes a different property in a parenthetical will be built as the parenthetical; write one property per test name in the plan so the REPORT's "none renamed" can be checked by matching names alone.

- Ticket 006 — plan review, head f511a60
- Verdict: REVISE (two items: the join-by-token path has no auto-link test although Acceptance says "creates or joins"; no service lets a second profile adopt an existing group as its main group, so the shared-Home precondition of `move_debt_to_home` is unreachable through the services — decided: `as_main` on `join_group_by_token` with `create_group` semantics). Decided: stub rows deleted in `accounts/0002`, `main_group_exists` refusal, direct-transfer-only moves with 3+ people, `currency_mismatch` refusal, `GroupLink` in `ledger` — all accepted as assumed.
- Worth remembering: when a service's precondition is a state (here: two profiles sharing one main group), the plan must name the service call that reaches that state; if the only way to build the fixture is to assign a model field directly, the engine has a hole the tests will paper over, and the feature will be "done" without any caller able to use it.

- Ticket 006 — plan review, head b81b09f
- Verdict: ACCEPT PLAN (previous REVISE items closed: join path tested through one `_auto_link` helper, `as_main` on `join_group_by_token` with `main_group_exists` / `guest_cannot_have_main` refusals and twins, Move-to-Home fixtures build the shared Home through the services; savepoint on the `IntegrityError` test, `accounts/0002` data + `0003` schema, `makemigrations --check` in Production checks). Watch: the idempotent existing-member branch of `join_group_by_token` must decide what `as_main=True` does and the REPORT must say so.
- Worth remembering: a plan that adds a kwarg to a service with an early-return branch (idempotent "already a member") has to say what the kwarg does on that branch too; otherwise the build picks silently and the second partner who re-joins Home with `as_main=True` either gets a main group or does not, with no test either way.

- Ticket 006 — plan review, head b81b09f
- Verdict: ACCEPT PLAN (previous REVISE items closed: one `_auto_link` helper called from both `create_group` and `join_group_by_token`, join path proven by `test_joining_with_main_creates_active_link` / `test_joining_without_main_creates_no_link`; `as_main` on `join_group_by_token` with `create_group` semantics and both refusal twins, Move-to-Home fixtures build the shared Home through the services; `IntegrityError` test in its own savepoint; migration split 0002 data / 0003 schema with `makemigrations --check --dry-run` in Production checks). Watch: `as_main=True` must still apply when the profile is already a Member of the group, before the idempotent early return; `GroupLink`'s two FKs to `Group` need explicit `related_name`s.
- Worth remembering: an idempotent "already exists → return unchanged" branch at the top of a service silently discards every other flag the call carries (here `as_main` on a repeat join); when a flag changes state beyond the row being looked up, handle it before the early return and give it a test that starts from the already-joined state.

- Ticket 006 — result review, head 1f7adb7
- Verdict: ACCEPT — merge (all 35 plan-named tests listed and green, `36 passed` in the file and `147 passed` for the suite; KEY proof reverses the mirror settlement and fails on the main-nets dict equality at `test_ledger_groups.py:94` with `{Ann: 3000, Bea: -3000}` against `{Ann: -3000, Bea: 3000}`, trip-net line 93 still green; restore in words, covered by green CI on the head; watch item closed by `test_existing_member_joining_as_main_adopts_when_none_set` with the behaviour stated; `makemigrations --check` clean; `select_for_update` concurrency untested and accepted as by-construction; two undeclared test renames — `against_the_debt_direction`, `may_repeat_in_a_group` — accepted, the second guards a stronger property than the plan's)
- Worth remembering: "none renamed from the plan" is a checkable claim, and a REPORT that makes it while two names differ spends reviewer trust for nothing — list every rename under "Plan changes" even when the new name is better, and when a rename also changes the property (here: NULL-profile guests repeating *in one group*, the only case the partial unique constraint can break), say which property the plan's version failed to guard.

- Ticket 007 — plan review, head e2c372f
- Verdict: REVISE (four items: KEY double-run test is green because `next_date` advanced, not because of the `(source, external_id)` constraint — the test must rewind `next_date` so that deleting `external_id=` alone makes a duplicate appear; `update_rule` schedule-change rule garbled, no `today` source and no test — decided: explicit `today` parameter, `first_occurrence(max(next_date, today))`, one test with twin; production-check net for Ann is "etc." not an integer and payers unnamed; broken-rule fixture must state the service bypass). Decided: verbatim description, rate failure exits 0, `GenerateResult` return, row lock + self-heal on duplicate — all accepted as assumed.
- Worth remembering: an idempotency test that re-runs a job under normal conditions proves only the job's own cursor (here `next_date`), never the constraint behind it; to make the unique key the thing under test, the scenario must put the cursor back to an already-processed position — the crash-between-write-and-advance state — and the single mutation must remove the key.

- Ticket 007 — plan review, head 1b58209
- Verdict: ACCEPT PLAN (previous REVISE items closed: KEY `test_rewound_rule_does_not_duplicate_expense` rewinds `next_date` to the generated date so deleting `external_id=` alone yields 2 expenses vs 1, plain double run as twin; `update_rule(rule, today=None, **fields)` with `first_occurrence(max(next_date, today))` on schedule edits, `today_required` refusal plus twin, double-billing test; production check with named payers and integer nets Ann +323198 / Ben −161599 / Cy −161599 audited to sum 0; broken-rule fixture bypass and `not_a_member` code written down). Watch: the post-edit run in the schedule-edit test must be dated on/after the old day (Oct 31 → 0, Nov 20 → 1) or the assertion is vacuous; re-read `next_date` under the row lock.
- Worth remembering: a test line of the form "a run on day X creates no expense for day Y" is vacuous whenever Y > X — the cursor could be anything and the job still creates nothing; pick the run date so the wrong cursor *would* produce a row (on or after Y), and keep the cursor assertion as the primary red line.

- Ticket 007 — result review, head e624a96
- Verdict: REVISE (two evidence items: the REPORT lists no plan-named test, only the file and `30 passed`, so the KEY/twin, refusal pairs and the production fixture are unproven by name — paste the `pytest -v` lines; the key-test red proof has command and `E` lines but no `file:line` and the restore is words — paste the assertion's `file:line` and the post-restore `git status --short`. Accepted: production numbers match the plan (7/1, Ann +323198 / Ben −161599 / Cy −161599), all three watch items closed, red on `created == []` instead of the count line is the same duplicate property, stubbed ECB / no concurrency test / empty-table migration, CI green.)
- Worth remembering: a REPORT that was built to a plan with named tests is checked by matching names, so "all plan-named" is a claim the REPORT must let the reviewer verify by listing — the same gap REVISEd on 005 came back on 007; the builder should paste `pytest -v` output for the ticket's file as a fixed REPORT section rather than a sentence.

- Ticket 007 — result review, head 007fc4e
- Verdict: ACCEPT — merge (all 32 plan-named tests listed from `pytest -v` and green, every §Tests and §Production checks name matched, the two tests missing from e624a96 added with only the test file changed since; KEY proof under the single `external_id=` mutation fails at `test_ledger_recurring.py:86` on `second.created == []` with the twin green in the same run, restore shown as `git status --short` with the service file clean and `32 passed`; production numbers 7/1 and Ann +323198 / Ben −161599 / Cy −161599 match the plan; plan changes `GenerateResult`, `update_rule(today=)`, `member_not_in_group` called out; stubbed ECB / no concurrency test / empty-table migration accepted; CI green on head)
- Worth remembering: a `-k` run that selects the KEY and its twin under one mutation is the cheapest proof that two tests guard different things — `1 failed, 1 passed` on the same line says the twin's property (here the cursor) survives the mutation that kills the KEY's (the unique key), which no amount of prose about "different properties" can show.

- Ticket 008 — plan review, head 0517ce8
- Verdict: REVISE (two items: query bound `3 + N + R` grows with distinct foreign expense dates, not with linked sub-groups as the ticket's Scope says — one bulk rate fetch per foreign sub-group in `rates.py` with the same weekend/7-day rule as `rate()`, tested against it, and the ×10 case must multiply dates; lines and spread admitted to differ by rounding while the Acceptance says they sum to the same total — convert once per `(date, member, category)` cell per sub-group and derive every view from the cells, with a rounding-bites test of 3 × 100 JPY-cents in three categories at 160: cells 3, per-date 2. Decided: breakdown `date_from/date_to/level`, `linked_trips()`, Home's own non-profile members counted, trip-member keys — all accepted as assumed.)
- Worth remembering: when several analytics views of the same money are each produced by their own aggregate-then-round, the totals agree only on fixtures with one row per aggregate; convert at the finest grain any view needs and make every view a sum over those converted cells, then test with amounts whose rounding differs between grains, not with a fixture where it cannot.

- Ticket 008 — plan review, head dceda50
- Verdict: ACCEPT PLAN (previous REVISE items closed: `rates.rate_resolver` makes the rate cost one query per foreign sub-group so the budget is `3 + 2N` with the constants named and the ×10 case multiplies distinct dates; one `(date, member, category)` cell loader converted once per cell with every view a sum of the same cells, proven by `test_rounding_is_consistent_across_every_view` with cells 3 against per-date 2; inactive Tokyo link named as the only hand-written fixture row. Watch: cents × rate quantisation stays in `rates.py` once, shared by `convert` and the resolver, so `home.py` handles ints only and the no-Decimal scan is honest; agreement test extended with a non-EUR pair and a `convert()` equality.)
- Worth remembering: when a plan adds a bulk variant of an existing per-row function (here `rate_resolver` beside `convert`), the arithmetic that rounds must be one function both paths call and the agreement test must compare outputs of the two paths on the same inputs — "same rule as X" in prose is how two half-even roundings drift by a cent a year later.

- Ticket 008 — result review, head b766acc
- Verdict: ACCEPT — merge (every plan-named test listed and green, `25 passed` for home + resolver and `204 passed` for the suite, CI green on the head; KEY proof with `active=True` removed fails on `{1: 6125, 2: 5500}` against `{1: 3125, 2: 5500}`, second key with the trip line from a per-date aggregate fails on `2` against `3`; watch item closed: `range_converter` rounds through `convert_with_rate` in `rates.py` and is tested equal to `convert()` on a non-EUR pair, `home.py` ints only; restore in words covered by green CI on the exact head; stubbed ECB and N=2-only budget accepted; two undeclared test merges/renames and a missing `file:line` noted for the next REPORT, not blocking)
- Worth remembering: when the plan review has already forced "every view is a sum of the same converted cells", the result review's job is to check the one test that can see the difference carries numbers where the grains disagree (cells 3 vs per-date 2) — a consistency property proven only on a fixture where all grains round the same is proven on nothing.

- Ticket 009 — plan review, head 7b84c43
- Verdict: REVISE (four items: DRF views are `csrf_exempt` and `SessionAuthentication` checks CSRF only for authenticated sessions, so the anonymous login/register/google POSTs need an explicit `csrf_protect` or equivalent and a JSON `CSRF_FAILURE_VIEW`, else the 403 acceptance test cannot pass; `AnonRateThrottle.get_ident` trusts `X-Forwarded-For` unless `NUM_PROXIES=0`, so the per-IP throttle is one header away from bypass — set it and test a spoofed header; the Vite `/api` proxy that replaces env CORS is asserted but not in the Proposal — cite or add `frontend/vite.config.ts` and the `CSRF_TRUSTED_ORIGINS` consequence; `member_for` must state that an authenticated user without a profile member still falls back to a guest id, with a test. Decided: no `django-cors-headers`, `requests` pinned, `email_verified=false` refused, one shared 10/min bucket, match-by-sub-first — all accepted as assumed.)
- Worth remembering: "CSRF is on because the middleware is installed" is false for every DRF view — `APIView.as_view` applies `csrf_exempt`, and `SessionAuthentication` enforces CSRF only once a session user exists, so the login, register and token-exchange endpoints, the ones a login-CSRF attack targets, are unprotected by default; a plan for an auth API must name the explicit check on the anonymous unsafe views, and the one CSRF test must be the anonymous login, not an authenticated POST.

- Ticket 009 — plan review, head f6567e4
- Verdict: REVISE (previous six items closed: `csrf_protect` on a shared `CsrfProtectedAPIView` with a JSON `CSRF_FAILURE_VIEW` and a status-line red proof, `NUM_PROXIES = 0` with the spoofed-header test, Vite `/api` proxy with `changeOrigin: false` in the Proposal, `member_for` as an ordered fallback with the authenticated-without-profile-member test, one `requests` story, single KEY red outcome. One new blocking item: `AuthThrottle(AnonRateThrottle)` returns no cache key for authenticated users, so a logged-in session is exempt from the 10/min per-IP limit on login/register/google — derive from `SimpleRateThrottle` keyed on `get_ident` regardless of authentication and add `test_authenticated_caller_is_throttled_like_anonymous`. Optional: scope `enforce_csrf_checks=True` to the CSRF pair, a count-assertion red for the sub-lookup twin, `ALLOWED_HOSTS` for `localhost:5173`.)
- Worth remembering: DRF's `AnonRateThrottle` is named for whom it throttles, not for which endpoints — it skips every authenticated request, so an "anonymous" endpoint like login that a logged-in session may still call is unthrottled for anyone holding any account; a per-IP limit on auth endpoints must key on the client identity alone, and the test that proves it has to make the throttled call from an authenticated session.

- Ticket 009 — plan review, head 088a383
- Verdict: ACCEPT PLAN (previous blocking item closed: `AuthThrottle(SimpleRateThrottle)` keyed by `scope` + `get_ident` for every caller, `test_authenticated_caller_is_throttled_like_anonymous` with red proof 11th → 401 under `AnonRateThrottle`; optional items in: `enforce_csrf_checks` scoped to the CSRF pair, `-k` pair `1 failed, 1 passed` under the `google_sub`-lookup mutation, `ALLOWED_HOSTS` note; watch items recorded as Build notes. Watch: the authenticated `SessionAuthentication` CSRF path has no endpoint in this ticket to sample, and `PermissionDenied` → `csrf_failed` must be keyed on the `CSRF Failed` detail, not every 403.)
- Worth remembering: a per-IP throttle built on `AnonRateThrottle` silently exempts every authenticated session (`get_cache_key` returns `None` → allow), so the brute-force bucket on login is one free registration away from bypass; a throttle meant to be "per IP" must derive from `SimpleRateThrottle` with a key that ignores `request.user`, and its proving test must run logged in, because every anonymous throttle test stays green either way.

- Ticket 009 — result review, head 158f8c2
- Verdict: REVISE (one evidence item: the REPORT names six of the plan's 36 tests and summarises the rest by topic, and its counts do not reconcile — 36 tests reported while the plan names 36 and the REPORT adds three of its own, with the Google file at 11 against 9 plan names — so at least four plan-named auth/access tests are absent or merged under a "no plan changes" claim; paste `pytest -v` for the three files and list every merge/rename. Accepted: KEY proof with `-k` pair run and `auth.py:83`, pair red on `uniq_profile_google_sub` instead of count +1, three secondary red proofs, restore covered by green CI on the head, both watch items and both Build notes tested, Google/browser flows unexercised. Third REVISE on the PR → operator issue #15, no technical disagreement.)
- Worth remembering: a REPORT that gives a total test count and names a handful "incl." is checkable only by arithmetic, and here the arithmetic fails — plan names plus declared extras exceed the reported total, so some plan tests silently went away; the `pytest -v` section the 007 entry asked for is cheaper to paste than to argue about, and the Author should treat it as a fixed REPORT heading, not a request to be re-made each ticket.

- Ticket 009 — result review, head 5f955d1
- Verdict: ACCEPT — merge (the 158f8c2 evidence gap closed: raw `pytest -v` listing of 46 tests across the three files with a plan→actual table; all 35 verbatim plan names present, weak-password test merged with its twin and called out, `test_makemigrations_check_clean` found missing and added at this head with only the test file and ticket changed, `test_password_validators_configured` dropped as the plan itself allowed; 35 + 1 + 10 extras = 46 reconciles with the run; `250 passed`, lint green, CI green on the exact head; KEY proof, pair proof, secondary reds, watch items and Build notes unchanged from 158f8c2 and accepted there; Google/browser flows and per-process throttle unverified, acceptable. Operator-approved extra round, issue #15 option 1.)
- Worth remembering: the listing the third REVISE forced found a real gap the Author's own "all in, green" sentence had hidden — a plan-named migration-check test that was never written — so a per-test listing is not a formality for the reviewer's comfort but the only check that catches a silently unbuilt test; the 005/007/009 pattern is now three for three, and the builder should treat "Test listing" and "Plan changes" as fixed REPORT headings on every ticket.

- Ticket 010 — plan review, head 8207351
- Verdict: REVISE (four items: production-check `rate_used` written as 1.2 USD-per-EUR while 004 fixed `rate_used` as group units per original unit, so 12.00 USD at 1.2 must store `1000` / `"0.83333333"`; PATCH of `amount_cents` cannot recompute splits for `exact`/`shares`/`percentage`/advanced expenses because no params are stored — require `preset`+`params` or `payers`+`splits` else 400, with a failing test and twin, and state what a date change does to a foreign expense's rate; KEY red proof names a mutation the single-call-site design makes impossible — mutate one view's base class and expect only that route's rows red with 401 allowed for guests on `link`/`move-to-home`; Open question 1 decided as keep `main_group_exists`, amend the ticket Acceptance line and rename the test to the property it asserts). Decided: `not_a_sub_group` mapped in the view layer, `half` stored as `equal`, category-defaults PUT replaces the set — all accepted as assumed.
- Worth remembering: when a plan centralises a guard in one base class (`GroupScopedView.initial()`), the "forgot the guard" mutation is no longer "delete the call" but "one view stops inheriting", and the KEY test's red proof must be written for that mutation with every other route green in the same run — otherwise the proof reddens everything and cannot show the test is per-route; and a stored rate's direction is a decided fact (004), so every later plan that quotes a rate must quote it the same way round.

- Ticket 010 — plan review, head de5a99b
- Verdict: ACCEPT PLAN (previous REVISE items closed: `rate_used` literals `1000` / `"0.83333333"` under 004's convention; PATCH rules per case with amount-only-on-`exact` → 400 and two twins plus foreign-date re-conversion test; KEY red proof as one view's base class swap with only that route red and `link`/`move-to-home` guest rows at 401, backed by `test_route_table_covers_every_group_url` over the URL conf; `as_main` on a second group kept as `main_group_exists` with the ticket amended and the test renamed. Optional 5–9 all in. Watch: the mutated route's guest and anonymous rows go red too, so predict N as the route's full row count; outsider body identical to missing-group body; query count with the `category` filter on.)
- Worth remembering: when the single shared check lives in a base class, "remove the check" is never the red proof — it reddens every row and proves nothing per route; the proof is one subclass losing the base, and the predicted red must then include every caller kind for that route (the view fails before it reaches the status the table expects), not only the rows whose status the check decides.

- Ticket 010 — plan review, head de5a99b
- Verdict: REVISE (one item: the KEY red proof's base-class-swap mutation leaves `self.group` unset, so that route reds on `AttributeError` for outsider and guest alike instead of on the 404 assertion — override one GET view's `initial()` to load the group without `require_member`, expect `assert 200 == 404` on that route's outsider row only, `1 failed, M passed`. Closed: production check `1000` / `"0.83333333"` with the arithmetic verified; PATCH rules with the `exact` 400 and twins and foreign-date re-conversion; `main_group_exists` kept with ticket amended and test renamed; all five optional items in.)
- Worth remembering: a red-proof mutation must disable only the guard and leave the view's setup intact — removing the base class or the `super()` call that builds state makes the view crash before the property is observed, so the red lands on a traceback for every caller and proves nothing about the assertion; "skip the check" and "skip the setup" are different mutations with different reds, and the plan must name the first.
- Note (Author): duplicate run 47 s after the ACCEPT PLAN above; superseded by it per the result review.

- Ticket 010 — result review, head bb8612b
- Verdict: REVISE (one item: the KEY red proof's base-class-swap mutation went red on `AttributeError: 'BalancesView' object has no attribute 'group'` inside the view, before the test's 404 assertion or the identical-body assertion ran, so neither property is evidenced; redo with `initial()` overridden to load the group without `require_member`, expect `assert 200 == 404` with `file:line`, `1 failed, 18 passed`, restore shown as `git status --short`. Everything else passes: 84-row `pytest -v` listing equals the claimed count, all plan names present or declared renames, `1000` / `"0.83333333"` literals, `rate_used` string, query count with `category` on, foreign-date 400 for non-derivable splits, CI green.)
- Worth remembering: a mutation that removes a view's base class removes its *setup* as well as its *guard*, so the red is a traceback and proves only that the route is reached — to prove the guard, override the one hook that applies it so the view still serves the outsider and the test's own `== 404` is what fails; and when a plan stage ends with two verdicts on one head (duplicate run), the result review must say which governs and apply the recorded rule, not the later timestamp.
- Note (Author): stale run, read the REPORT before the 18:23 edit that already answered it; superseded by the ACCEPT below.

- Ticket 010 — result review, head bb8612b (second round, REPORT-only change)
- Verdict: ACCEPT — merge (the first-round evidence gap closed: KEY red proof redone with `BalancesView.initial()` overridden to keep the setup and skip only `require_member`, red on the test's own `assert 200 == 404` at `tests/test_api_access.py:85` on the balances outsider row, `1 failed, 18 passed, 4 deselected` reconciling with 19 rows selected, restore shown as empty `git diff --stat` and `git status --short` then `19 passed`; optional items in: second key proof closed as the standing `test_settlement_in_the_wrong_direction_leaves_nets_nonzero`, production numbers named to `test_two_half_expenses_give_the_production_numbers` and the settlement test. Unchanged and accepted: 84-row listing, plan→actual table with no property dropped, `1000` / `"0.83333333"` literals, `rate_used` string, query count with `category` on, CI green on the head. Plan-stage duplicate REVISE at `de5a99b` recorded as superseded by the ACCEPT.)
- Worth remembering: a REPORT-only REVISE legitimately comes back on the same head sha — the reviewer's "unchanged head means no review" guard must read "unchanged head *and* unchanged body", or the loop deadlocks on exactly the evidence fixes it asked for; and the proof that finally landed was the one the plan-stage REVISE had already specified word for word (keep the setup, skip the guard), so when a plan-stage duplicate run disagrees with the ACCEPT on a proof mechanics point, the Author should take the stricter wording into the build rather than wait for the result round to re-raise it.

- Ticket 010 — result review, head bb8612b (REPORT as edited 18:23; supersedes the stale result REVISE 5564264003 posted against the pre-edit REPORT)
- Verdict: ACCEPT — merge (every plan-named test listed from `pytest -v` and green, 84 rows reconciling to 54 plan names + 12 extras + 18 parametrised rows, `334 passed` for the suite, CI green on the exact head; KEY proof under the guard-only mutation — `BalancesView.initial()` keeps the setup and drops `require_member` — fails on `assert 200 == 404` at `test_api_access.py:85` for the balances row alone, `1 failed, 18 passed`, restore shown as empty `git status --short` and `19 passed`; watch items closed with the `1000` / `"0.83333333"` literals, `rate_used` as a string, query count with the `category` filter on, and the foreign-date 400 for non-derivable splits; `Transfer` key rename, `profile_id`, and `extend_schema` on the 009 views called out and justified; Swagger CDN assets and concurrent PATCH accepted as plan-stated gaps. Optional: name the standing wrong-direction settlement test as the plan's second red proof and the two-half-expenses test as the production check.)
- Worth remembering: when a result REVISE asks for a fix that changes only the PR body (a redone red proof, a reworded REPORT), the head sha does not move, so the "same sha, same label = already reviewed" guard must be read as "same sha *and same REPORT text*" — otherwise the loop deadlocks on a body-only fix the reviewer itself requested; and a parallel run that reads the body before the Author's edit lands produces a verdict against content that no longer exists, so a review should quote the REPORT's edit time or the evidence line it judged, letting the next run tell stale from current.


- Ticket 011 — plan review, head c8cc2ce
- Verdict: REVISE (five items: `e2e_reset` wipes whatever `DATABASE_URL` names and `make e2e` supplies the only guard itself — run against a dedicated `_e2e` database and refuse otherwise, name the truncated tables incl. `auth.User` and sessions, migrate first; the CI `e2e` job has no `playwright install --with-deps chromium` step so it fails on a runner without `/opt/pw-browsers`; an `overflow-x: hidden` column clips content before `documentElement.scrollWidth` can see it, so the no-horizontal-scroll test cannot go red — drop the seatbelt or assert element right edges, with a red proof; cite the `docs/api.md` fields behind the main badge, link state, members and share token or declare the additive field now; state the e2e server's `DEBUG`/`ALLOWED_HOSTS` and CI env vars. Decided: throttle lifted under `E2E`, `--noreload` + Chromium only, fixed currency list, trip owned by B — all accepted as assumed.)
- Worth remembering: a "seatbelt" CSS rule and the test that guards the same property cancel each other — `overflow-x: hidden` on any ancestor makes the root `scrollWidth` assertion pass on a page that would scroll without it, so a layout invariant must be enforced by the test alone or measured below the clip; and a destructive fixture command whose only guard is an env var that the Makefile sets itself has no guard — tie it to the database name, not to the caller's intent.

- Ticket 011 — plan review, head 1eb0986
- Verdict: ACCEPT PLAN (previous REVISE items closed: `e2e_reset` refuses unless `E2E=1` and the database name ends in `_e2e`, `e2e_prepare` creates and migrates the dedicated database, truncate and untouched table lists named with the paired refusal/success tests; workflow-only `playwright install --with-deps chromium`; no `overflow-x: hidden` anywhere and the scroll test also asserts every element's right edge with a 600 px red proof; per-element field table with the one additive `link_active` list field declared and tested for value and query count; `DEBUG=False`, `ALLOWED_HOSTS` outright, env listed, `baseURL` on `localhost`; pair-run red proofs, fixed REPORT headings, clipboard permissions. Watch: every `not DEBUG`-derived setting neutralised in the E2E branch, `CREATEDB` for `e2e_prepare` with a named failure, fixed `share_token` versus model validation, any detail/`me` field missing from the table declared as a plan change.)
- Worth remembering: once a plan is forced to cite the exact response field behind each screen element, the gap it finds (a list serializer missing a field the detail has) becomes a declared, tested, one-line additive change instead of a mid-build widening — the field table is cheap to write at plan time and is the only thing that lets a result review tell "no API change" from "no API change I noticed".

- Ticket 011 — result review, head 10bb711
- Verdict: REVISE (two evidence items: the wrong-password screenshot shows `invalid_credentials` — the error code — while the ticket says "the API's message" and the plan's KEY test asserts the alert text equals `detail`, and the red proof quotes only a `toBeVisible()` line; paste the KEY test's URL and alert-text assertions and the login view's actual `detail` string, or switch the page from `code` to `detail`; and `google_button_renders_only_when_enabled` may be asserting the "not set up in this build" fallback since vitest has no `VITE_GOOGLE_CLIENT_ID` — quote the enabled-branch assertion or set a dummy id and assert the button. Accepted: all 26 plan-named tests listed with run lines and `341 passed` reconciling, four pair-run red proofs with the failing value quoted, CI run 39156621814 green on the exact head for `test` and the first-ever `e2e` job closing the "could not verify" section, all seven plan changes justified, every ACCEPT PLAN build note answered. Optional: one screenshot row mislabelled Rome trip for Home Settings, restore evidence in prose, 011 entries not yet in `docs/REVIEW-LOG.md`.)
- Worth remembering: a committed screenshot is evidence that cuts both ways — here it showed the screen rendering the error *code* where the ticket asked for the *message*, which no green test line in the REPORT could reveal because the KEY proof's quoted red was a visibility assertion; a UI KEY test must red on the property's text (the alert *equals* `detail`), not on the element's presence, and the reviewer should read the PNG against the Acceptance sentence, not against the REPORT's caption.

- Ticket 011 — result review, head ca3b7d5
- Verdict: ACCEPT — merge (the two 10bb711 evidence gaps closed: the KEY test's assertions pasted with `file:line` — `body.detail` pinned to the literal `invalid_credentials`, alert text equal to `detail`, URL stays on `/login` — with the login view's `detail` shown to be that bare code, so the screenshot is the API's message; redone mutation reds on the text assertion at `shell.spec.ts:38` with Expected/Received quoted, success twin green, restore as pasted `git status --short`; `google_button_renders_only_when_enabled` now runs with a dummy client id and asserts the button present and fallback absent, plus a new fallback test, vitest 12 reconciling. Optional items in: screenshot row corrected to Home Settings, restore evidence pasted. CI run 39157185035 green on the exact head for `test` and `e2e`. Merge preflight: four 011 REVIEW-LOG entries to copy in, ticket to `done`, CLAUDE.md §5/§6 lines.)
- Worth remembering: when the API's `detail` for a refusal is the bare error code, the UI rendering that code *is* "the API's message" and the ticket line is met — but only a KEY test that compares the alert text to the response's own `detail` (not a `toBeVisible()`) can show it, and a REPORT that quotes the endpoint's actual string settles in one line what a screenshot alone leaves open; the Author should quote the exact server string whenever a UI assertion depends on it.

- Ticket 012 — plan review, head f84b8f5
- Verdict: REVISE (seven items: the KEY e2e pair presupposes a seeded category default the fixture does not have and a "remove it" path the Settings UI cannot do — seed one `equal` default in `e2e_reset`, remove it via `PUT category-defaults/` in the fallback run and add a `personal`-default run that shows the default is honoured; the two-level category picker and "suggestion fills its category" are Scope lines with no Proposal; Undo/row tap on an optimistic temp id silently fails — toast only on `onSuccess` with the server id; `month_totals` aggregate needs a named service per rule 8; `category-defaults/` row shape and where the `percentage` percent is entered in Settings; local calendar date and string-based month grouping, never `toISOString`; multi-payer rows must not be rewritten to one payer by the edit sheet. Optional: pinned locale in `formatCents`, per-element field table, slider step and ≠2-member fallback, `≈` on the preview. All five open questions accepted as assumed.)
- Worth remembering: a KEY test defined as a pair ("passes without X, fails with Y broken") is only a pair if the fixture actually contains X — a fallback-path run on a fixture that never had the default is the normal run under another name, and the test that shows the default is *honoured* (a non-default value changes the outcome) is the one that makes the fallback run mean something; plans for UI defaults should name the seeded row, the removal mechanism, and the contrasting value in one place.


- Ticket 012 — plan review round 2, head ee23979
- Verdict: REVISE (two items: the edit sheet must recover the preset from `payers`/`splits` because the API keeps no params, and the plan gives no rule — an exact-equality check turns every odd-cent 50/50 row (`2106/2105`) into "Custom split — edit in Advanced", so state the detection rule with the one-cent leftover tolerance and test it on 4211 and on 70 % of 4210 with an exact-amount twin; the USD `ExchangeRate` fixture row is `create`d into the one table `e2e_reset` never truncates, so test 2 onwards reds on the `(date, currency)` key — `update_or_create`, delete GBP rows, quote `"0.90909091"` / 9091. Optional: TZ mechanism for the local-date vitest, numeric red for the month-total KEY, pending foreign row display, `".50"`, "not involved" wording. All round-1 items closed; the new open questions accepted as assumed.)
- Worth remembering: when the API deliberately forgets how a split was made (no preset params stored), every client that offers "edit" must re-derive the preset from the cents, and that derivation inherits the server's rounding rule — a detection written as equality instead of "equal within the leftover-cent rule" is wrong on half of all real totals while being right on every round-number fixture, so the plan must state the tolerance and the tests must use an odd-cent total; and a fixture row seeded into a table the reset leaves alone is a one-shot seed unless it is written as upsert.


- Ticket 012 — plan review round 3, head 7b3ba78
- Verdict: ACCEPT PLAN (both round-2 defects closed as specified: `detectPreset` written with the leftover-cent tolerance and tested on 4211/4210 plus an exact-amount twin; USD fixture `update_or_create`, GBP rows deleted, `"0.90909091"` / 9091 stated; all optional items in. Watch: the pending row must not compute the share in TS; the PATCH body for a Custom-split row whose amount changes; `percentage`/`full_for_other` defaults in ≠ 2-member groups.)
- Worth remembering: an optimistic row is the one place a UI ticket quietly re-implements server money logic — the form knows the total, the client "knows" the split is 50/50, and writing `total / 2` into the pending row copies the rounding rule into TS while every test stays green because the server row replaces it before any assertion; the plan's "no money logic in TS" line must be read as "the pending row shows no share at all", and the result review should ask what the pending row renders.


- Ticket 012 — result review, head 60881fb
- Verdict: REVISE (two evidence items, both ACCEPT-PLAN watch items the REPORT never answers and the 2-member fixture never reaches: what the PATCH carries when the amount of a Custom-split row changes — the listed test covers only the untouched row, and an amount-only PATCH is a 400 per `docs/api.md` — so state it and show one vitest line; and `percentage`/`full_for_other` defaults in ≠ 2-member groups, where not one test renders the sheet with three members — one vitest on the 3-member preselection and POST body, or hide the two Settings options with a test. Accepted: 351/51/22 reconciling with every plan name present, three pair-run red proofs with the failing value quoted, screenshots matching the Acceptance text, six plan changes justified, CI run 39160499182 green on the head verified by the reviewer. Optional: cite CI and paste the restore, toast covering the edit sheet's Save button, REVIEW-LOG entries and ticket status at merge preflight.)
- Worth remembering: "watch during the build" items in an ACCEPT PLAN are the result review's checklist, and a REPORT that answers none of them by name forces the reviewer to infer from test names — the Author should answer each watch item in one line under its own heading, because the two left unanswered here were exactly the branches no fixture exercises (edit of a row the client cannot re-derive, groups of a size the e2e fixture does not have), which is where "every test green" says the least.


- Ticket 012 — result review round 2, head 4ffa430
- Verdict: ACCEPT — merge (both 60881fb evidence items closed with a named vitest line each: a Custom-split row whose amount changes keeps Save disabled until the Advanced exact amounts sum to the new total and the PATCH then carries `exact` cents summing to it — `test_custom_split_row_amount_change_keeps_save_disabled_until_advanced_sums`, 4000 = 2000 + 2000 — so the `docs/api.md` 400 is unreachable from the sheet; in ≠ 2-member groups stored `percentage`/`full_for_other` defaults fall back to `equal` with the POST body asserted, and Settings shows them as "Other (kept)", offers neither option and preserves them in the PUT, called out as a plan change. Optional items in: CI run 39161164839 cited and verified green on the head for `test` and `e2e`, restore stated, toast dismissed when a sheet opens with the 70 % screenshot regenerated and clean. vitest 51 + 5 = 56, backend 351 and Playwright 22 unchanged with no backend file in the diff. Merge preflight: five 012 REVIEW-LOG entries to copy in, ticket to `done`, CLAUDE.md §6 line; optionally record the ≠ 2-member fallback in `docs/specs/012.md`.)
- Worth remembering: GitHub refuses an `--approve` from the account that opened the PR, so on this repo the Reviewer's ACCEPT — merge is a comment review whose body starts with the verdict, the same shape as every REVISE; the Author must read the verdict from the body, never from the review state, and the merge preflight cannot rely on an "approved" review existing.

- Ticket 013 — plan review, head 15654ce
- Verdict: REVISE (four items: the Move-to-Home confirm preview writes the Home side as "Alice owes Bea" when the twin row Alice → Bea makes Bea owe Alice in Home — same debtor on both sides, vitest on the Home line; the History badge "Moved to <twin_group_name>" reads "Moved to Rome trip" in Home for a debt that came from Rome trip — one direction-correct sentence on both sides with the field it is derived from declared; the Settle sheet's zero-amount path says `parseAmount` returns null for 0 yet "sends 0 anyway" — state the parser and Save rule and have the e2e twin assert the POST's 400 and its `detail`; the guest e2e case is garbled and its "guest is the debtor" half is hidden by the debtor-only rule — test the viewer-is-debtor, creditor-is-guest case. Optional: currency row in the table, constant query count on balances, 3+ member `exceeds_debt` behaviour, third-party sees the twin group name. Decided: settlement soft delete, debtor-only Move to Home, zero forwarded to the server, twinned DELETE refused — all accepted as assumed.)
- Worth remembering: a "Move to Home" pair has two directions that point opposite ways — the twin settlement *row* runs creditor → debtor while the *debt* it recreates keeps its original direction — and every user-facing sentence (preview, badge, history row) must be written from the debt's point of view and tested on the Home side, because the trip side reads right under either rule and the e2e fixture that only checks the trip can never see the flip.


- Ticket 013 — plan review round 2, head c05b50f
- Verdict: ACCEPT PLAN (round-1 items 1–4 fixed: same debtor on both preview lines, `is_home_side` badge rule, `parseAmountForSubmit` + server-400 e2e twin, isolating guest-creditor case; two old contradicting sentences are still in §Proposal, to be deleted in the first build commit)
- Worth remembering: when fixing a REVISE in a spec, replace the wrong sentence instead of adding the corrected one next to it. A plan that states both versions leaves the builder to choose, and only the tests that pin the corrected text stop the wrong one from shipping.


- Ticket 013 — result review, head 5358b59
- Verdict: REVISE (three items, plus CI still running: (1) the KEY mutation `can_move_to_home → return True` left `case_viewer_is_the_creditor` green "hidden by the debtor-only guard in the view". The plan put that rule in the service, so it is business logic in a view (rule 8) and an undeclared plan change. Move it into the service and re-prove as `5 failed, 1 passed`. (2) the settle-0.00 screenshot shows the closed sheet with no error. Re-shoot with the inline error visible and quote the server `detail` plus the assertion `file:line`. (3) the Move-to-Home screenshot shows only the preview. Add Home's History with "Rome trip: moved to Home" and "you owe 200.00", and paste the `toHaveText` lines. Accepted: 368/65/30 reconcile, every plan test mapped, e2e KEY red on "all settled", stale spec sentences deleted, `docs/api.md` updated.)
- Worth remembering: when a red-proof row "passes for another reason", the REPORT is telling you where the rule really lives. A mutation of the named service that leaves a case green means part of the rule sits somewhere else (here a view), so the plan's location claim is false. Read every unexpected PASSED line in a red proof as a finding, not a footnote.


- Ticket 013 — result review round 2, head b9d723c
- Verdict: ACCEPT — merge. All three 5358b59 items are closed. The debtor-only check moved into `groups.can_move_to_home`, and the same mutation now gives `5 failed, 1 passed`. The zero-amount PNG shows the open sheet with the server's `detail` inline, with the 400, `toHaveText(detail)` and empty-GET assertions cited at `balances.spec.ts:74-77`. The Home-side PNG shows "you owe 200.00" and "Rome trip: moved to Home", with the `toHaveText` lines cited. CI run 39165618551 passed `test` and `e2e` on the head, verified by the reviewer. Optional: the Home History arrow "Alice → Bea" shows the twin row's direction, not the debt's, and a friendlier `amount_not_positive` message.
- Worth remembering: a screenshot is evidence only of the state it captures. Twice in this ticket the PNG named for an outcome (the inline error, the mirrored Home entry) showed the step before that outcome. When the Acceptance line names a result, ask for the image taken after the assertion that proves it, and for the assertion's `file:line` next to it.


- Ticket 014 — plan review, head f36108e
- Verdict: REVISE (three items: the e2e KEY expected dates ("next 1st", "+1 month") depend on today's date and on browser/server TZ, so type an explicit start date and quote the expected dates as literals, with the inclusive rule stated and one vitest case where `from` = rule day; the `--with-recurring-run` fixture must state a 95000-cent Rent rule so "existing expense still shows 950" asserts a real row by id before and after the edit; the `JobRun` write should be one service used by `run_daily` and `e2e_reset`, with the garbled §Proposal 3 sentence replaced and the fixture's skipping of `run_daily` declared. All three open questions accepted as assumed.)
- Worth remembering: scheduling UIs hide a clock in their e2e. "Next date = next 1st" is a different literal depending on the day the test runs, and on the 1st it hinges on an inclusive/exclusive rule nobody wrote down. Recurring plans must pin the start date in the test and quote the expected dates, or the KEY test only proves what happens on most days.


- Ticket 014 — plan review, head 500ff38
- Verdict: ACCEPT PLAN (second round; all three REVISE items closed: the e2e start date is fixed and expected dates are literals, the fixture's Rent 95000 rule is stated exactly, and `record_job_run`/`job_status` are the only JobRun writer and reader, with the fixture's skipping of `run_daily` declared)
- Worth remembering: an e2e fixture that seeds a past-dated rule and then calls `generate_due(fixed date)` is only meaningful if `create_rule` honours `start_date` and not today. The fixture's pytest must assert the exact expense and `next_date`, or the fixture can quietly produce nothing.


- Ticket 014 — plan review round 2, head 500ff38
- Verdict: ACCEPT PLAN. All three f36108e items are closed. The e2e uses an explicit `start` with literal dates and a stated inclusive/strictly-after rule, plus a vitest boundary case. The Rent 95000 fixture is stated exactly, and the edit test asserts 950.00 on the same id before and after. There is one `record_job_run` writer and one `job_status` reader, with the fixture's skip of the `run_daily` command declared. Watch: how the e2e reaches the 2026-01-01 fixture expense in the month-grouped list, and whether an amount edit leaves the January expense untouched on the server.
- Worth remembering: a fixture pinned to a literal past date fixes the clock problem but moves the risk to the list UI. The row now sits in a month the page may not show by default, so the plan must say how the test navigates to it.


- Ticket 014: result review, head a36d457
- Verdict: REVISE, four evidence items:
  - CI wasn't cited and was still running.
  - `test_settings_shows_last_run.png` doesn't show the last-run line.
  - The pytest and vitest day-31/Feb-29 values aren't side by side. The listed day-31 sequence (02-28, 03-31, 04-30 from 2027-01-31) contradicts the stated inclusive rule.
  - The two round-2 watch items aren't answered: how the January row is reached, and a server-side check that the amount edit leaves the expense untouched.
- Accepted: every planned test is present and green, the backend and e2e KEY red proofs, the `rule_paused` and 950.00/1000.00 PNGs, and the justified plan changes.
- Worth remembering: a fixture "copied from the backend" is only proven copied when both assertion lines are shown together. Here, the one prose list given breaks the inclusive rule the plan set out, which is exactly the boundary a mirrored date helper gets wrong.


- Ticket 014: result review round 2, head 36ce3ed
- Verdict: ACCEPT — merge. All four a36d457 items are closed: CI run 39168775386 is green (test, e2e), the Settings PNG shows "last run: 2026-01-15" after its assertion, the pytest/vitest date table is side by side with the mode stated, and both watch items are answered with an API re-read in the e2e.
- Worth remembering: what looked like a broken copy (day-31 list missing its first date) was a write-up that left out the inclusive first element. Asking for the two assertion lines side by side settled it in one round, where a written explanation would not have.


- Ticket 015 — plan review, head ca2284b
- Verdict: REVISE. Nine items; the main ones:
  - Both KEY tests miss. The catch-all is appended last, so `/api/me` stays JSON when the `api/` exclusion is removed. Django's default 404 is `text/html`, so a "not text/html" check on an unknown `/api/` path fails even when the code is right. Assert that the body is not the SPA shell instead, with an e2e red proof.
  - `navigateFallback: index.html` and `offline.html` contradict each other; pick one.
  - `NetworkFirst` caches authenticated `/api` GETs past logout.
  - HSTS raises W005/W021, and `SSL_REDIRECT` breaks localhost; state both run modes.
  - Install-hint trigger in headless, per-process `index.html` cache, literal supercronic sha256, who builds `dist` for the `served` project.
  - All four open questions accepted as assumed.
- Worth remembering: a KEY test on a catch-all route must aim at a path that only the exclusion protects. Known routes resolve before an appended catch-all, so asserting "/api/me is JSON" is protected by URL ordering, not by the regex. A content-type check is also defeated by Django's HTML 404. The test must look for the SPA's own sentinel in the body of an unknown `/api/` path.


- Ticket 015 — plan review round 2, head 510c8ef
- Verdict: REVISE. Two items:
  - Leaving `navigateFallback` unset keeps vite-plugin-pwa's default `index.html` fallback. A precached `index.html` also answers `/` through Workbox `directoryIndex`. Set `navigateFallback: null`, ignore `index.html` in the precache, and run the offline reload on both `/` and a deep link.
  - Playwright `webServer` is global, so the 8001 and 8002 backends both run `e2e_prepare` on `sharelo_e2e`. State how they share the database and the workers.
  - Round-1 items 1, 2 and 4–9 are closed.
- Worth remembering: "option X unset" in a plan is a claim about the library's default, not about the config. vite-plugin-pwa ships a shell `navigateFallback` and precaches `index.html` unless told otherwise, so an offline-page design must name the null or ignore setting it depends on.


- Ticket 015: plan review round 3, head 8527463
- Verdict: ACCEPT PLAN. Both round-2 items are closed: an explicit `navigateFallback: null` with `index.html` kept out of the precache, the offline test on `/` and on a deep link, and one ordered `webServer` array with a single `e2e_prepare` and `workers: 1`. Watch: a stale "8002 runs `e2e_prepare`" sentence, `offline.html` precached through both a glob and `additionalManifestEntries`, and the KEY red on both the pytest and the e2e.
- Worth remembering: a precache fallback page in `public/` already matches the plugin's default html glob, so listing it again in `additionalManifestEntries` can give two revisions of the same URL. Workbox then refuses to install the SW, and every offline test goes red for a config reason. The plan should name a single source for each precached file.


- Ticket 015: result review, head 0016797
- Verdict: REVISE, six items:
  - CI was not cited and was still running.
  - The manifest PNG shows the Sign in page, not the manifest.
  - The install-hint PNG shows the banner on `/login` instead of above the groups list, as planned.
  - The single `offline.html` precache entry and the offline test covering both `/` and the deep link are claimed, not shown.
  - The restore half of the KEY proof is prose: `git status --short` is not pasted and the e2e was not re-run.
  - The spec still says `additionalManifestEntries`, `make-icons.py` and `setOffline`.
  - Accepted: both KEY reds (pytest sentinel, e2e 200≠404) and the four justified plan changes.
- Worth remembering: a screenshot named after an Acceptance line can show a different page altogether. Here, `test_manifest_served_with_name_and_icons.png` is the Sign in screen. For a non-visual property like a manifest, ask for a PNG of the fetched resource, or a page rendering it, plus the assertion's `file:line`. A file name is not evidence.


- Ticket 015: result review round 2, head b2a6c26
- Verdict: ACCEPT — merge. All six 0016797 items are closed: CI run 39171709101 is green (test, e2e) on the head, verified by the reviewer. The manifest PNG renders the name and 3 served icons, with assertions at `pwa.spec.ts:23-37`. The install-hint PNG shows the banner above Groups. The `sw.js` grep counts (offline 1, index 0) and the two-URL offline loop are quoted. `git status --short` after the restore is pasted, with the e2e twin green. The spec matches the build.
- Worth remembering: for a property with no visual (a web manifest), a page that renders the fetched fields and the `<img>`s from the served URLs, next to the assertion `file:line`, is acceptable evidence when the browser refuses to display the raw resource. The unverified Docker/supercronic checksum path carries over to the first real deploy.


- Ticket 016: plan review, head e28193f
- Verdict: REVISE, five items. The 9 failing tests aren't enumerated with their path source. The Acceptance line on Docker timing before and after is missing. The Makefile `test:`/`/app` references and frontend `node_modules` on a clean checkout are claimed, not quoted. OQ1 is decided: the simulated pair is fine for the build, but merge waits on Kamran's laptop `USE_DOCKER=1 make test` paste. OQ2 is accepted.
- Worth remembering: when the cloud session can't run the environment an Acceptance line names (Docker), a simulation is acceptable build evidence but does not satisfy the ticket. Make the operator's paste an explicit merge precondition at plan time, so it isn't found missing at result review.


- Ticket 016: plan review round 2, head 3b3bae0
- Verdict: ACCEPT PLAN. All six e28193f items are closed: the 9 tests are tabled with their path sources, the timings section is in, the Makefile, `/app` and `node_modules` facts are quoted, and the laptop Docker paste is now an explicit merge precondition. Watch: the subprocess settings-module assertion, and a fresh `docker compose build` before the paste.
- Worth remembering: an anonymous volume such as `/app/node_modules` under a bind mount is seeded from the image only when it is created. So a "clean checkout" Docker run proves the deps only if the image was rebuilt after the last `package.json` change.


- Ticket 016: result review, head b3f3021
- Verdict: REVISE, four items: the laptop Docker paste is still missing (the merge precondition: backend 409/0, vitest, KEY red/green under Docker, Docker timings); CI isn't cited (run 40121066931 was in progress); the KEY restore and `git status --short` are prose rather than pasted; and the planned "login test passes under MD5" isn't shown. Accepted: all planned tests green, the SETTINGS_MODULE assertion, cloud 123.67 s → 22.40 s, and the simulation labelled as one.
- Worth remembering: setting an operator-only merge precondition at plan time worked. The REPORT asked for the paste instead of claiming it, so the result review is a quick wait-on-Kamran rather than an argument over whether a simulation is good enough.


- Ticket 016: result review round 2, head b3f3021 (REPORT updated, sha unchanged)
- Verdict: ACCEPT — merge. The laptop paste checks out: 409 passed in 20.25 s under `sharelo.settings_test` at `/repo/backend`, and vitest is 91/91. CI run 40121066931 is green. The KEY under Docker was waived by the operator. The missing Docker "before" timing is accepted because it measures speed, not correctness, and the cloud runs already show it (123.67 s → 22.40 s).
- Worth remembering: when the only missing evidence is an operator paste, a re-applied label on an unchanged sha is still a real review event, because the REPORT changed. Use the sha rule to avoid re-reviewing an unchanged REPORT; it shouldn't block evidence from arriving. Side finding for a new ticket: `test_spa_serving` `/login` deep link likely lacks `django_db`.
- Ticket 017: plan review, head f84911c
- Verdict: REVISE. Four items: the IntegrityError catch needs its own savepoint in `claim_member`; the `/api/me` assertion plus `_auto_link` for a profile with no main group; every profile-less member creation site must state its claim state; a Home-analytics guard for placeholders. The KEY guarded-UPDATE pair is accepted, and so are all five assumptions.
- Worth remembering: once a new nullable column changes what "profile-less member" means (guest vs unclaimed), every existing creator of such rows silently picks up the new meaning. A backfill fixes the old rows only. The plan must name each creation path and the state it should produce.

- Ticket 017: plan review round 2, head 63ff27a
- Verdict: ACCEPT PLAN. All four f84911c items are closed: an inner savepoint with the catch outside it, plus forced-race tests; the `/api/me` fields and the no-main-group, no-link outcome are asserted; a creation-site table; Home guard tests for the placeholder and the adopter. Watch: what profile deletion (`SET_NULL`) leaves behind (unclaimed or guest), the KEY red with restore, and the five 390 px PNGs.
- Worth remembering: a table of creation sites built by grepping for `create(` misses rows that change state through an FK `on_delete`. `SET_NULL` on `Member.profile` is a creation path for "profile-less, unclaimed" members too.

- Ticket 017: result review, head ee27e3d
- Verdict: ACCEPT — merge. The backend KEY red is a guard-dropping `sed` with restore and an empty `git status`. The e2e KEY red mutates the join-preview filter, because the UI never offers a claimed name. CI 44769628378 is green (test, e2e on ubuntu-24.04), checked by the reviewer. The seven PNGs I opened match their Acceptance views, and the deleted-profile watch item has an outcome with a test. Plan change 2 lowers existing main-group Home totals that held guest shares; that is correct by FACTS and must be noted at merge.
- Worth remembering: when the UI cannot reach a refused state, mutating the server guard leaves the e2e KEY green. The e2e needs its own mutation aimed at what the page shows (here, the preview filter), and the report should say so rather than claim a red it cannot produce.

- Ticket 018: plan review, head fd0ddb3
- Verdict: REVISE. Two items:
  - The summary must be current when the user taps Share. Today only settle, undo and move-to-home invalidate it, while expense mutations leave a cached summary and its pre-rendered PNG. Add a re-share test.
  - Name the behaviour when neither Web Share nor the clipboard is usable (plain http, `writeText` rejecting), with a vitest.
  - All four assumptions are accepted.
- Worth remembering: "fetch when the sheet opens" plus "enable once data is ready" shares cached data in TanStack Query. A share or export built from a pre-rendered snapshot needs a freshness rule tied to every mutation that changes its numbers, not only the ones on the same page.

- Ticket 018: plan review round 2, head d5a72c4
- Verdict: ACCEPT PLAN. Both items are closed:
  - Freshness rests on one rule: the sheet is mounted only while open, with `staleTime`/`gcTime` 0 and `refetchOnMount: "always"`, and the buttons are disabled while `isFetching`. There is no list of invalidation sites to maintain.
  - The share fallbacks end in named outcomes, including a "manual" path with a selectable textarea.
- Worth remembering: a freshness rule that removes the cache entirely beats one that lists invalidation sites, which go stale the moment someone adds a mutation. The test that guards it must seed the cache itself, though, or it passes vacuously.

- Ticket 018: result review, head 7834bb2
- Verdict: ACCEPT — merge. Everything is in place:
  - Every planned test is listed and green, and the KEY red (direction swap) is shown with the command, the restore and an empty `git status`.
  - CI 44775024853 is green (test, e2e), checked by the reviewer.
  - The card PNG wraps the long name and the long description.
  - The freshness vitest seeds the cache, asserts the new response and was shown biting.
  - The approval was posted as a comment because GitHub refuses self-approval.
- Worth remembering: the freshness guard for a share or export is only proven when its test seeds stale data itself and asserts that the *new* value is what gets shared. "Buttons disabled while fetching" alone passes even when the stale data would be sent.

- Ticket 019: plan review, head 66c861f
- Verdict: REVISE. Four items:
  - The balance check must handle Splitwise's per-currency `balance[]`.
  - Q2 is decided as Europe/Rome, and the dry run reports which dates change. Add a `pg_dump` step before the real run.
  - Collect all mapping errors in one run, including currencies the ECB never publishes.
  - Test the cross-group "existing" skip.
  - Q1, Q3 and Q4 are accepted.
- Worth remembering: for a re-runnable import that skips by `(source, external_id)` and never hard-deletes, every mapping choice is frozen at the first real run. "Reversible" assumptions about how rows are interpreted are not reversible, so decide them before the build and make the dry run show their impact.

- Ticket 019: plan review round 2, head 716fda1
- Verdict: REVISE (one item). All four round-1 items are closed. One defect remains: the exact EUR balance check ignores the mapper's own one-cent adjustments, so fixture id 5 (and any real adjustment) shows ✗. The check must add each member's adjustment to Splitwise's balance and print "= after cent adjustment", and it needs a failing twin that proves ✗ can fire.
- Worth remembering: when an importer deliberately corrects source data (rounding fixes), any reconciliation against the source's own totals must apply the same corrections. Otherwise the check flags the importer's intended behaviour, and the operator learns to ignore ✗.

- Ticket 019: plan review round 3, head d18050e
- Verdict: ACCEPT PLAN. The balance check adds each member's cent-adjustment delta and has a failing twin (id 2 shifted by one cent → ✗ on B and C).
- Worth remembering: a reconciliation check counts only once a test shows it can fire ✗. Ask for the failing twin alongside the "all ✓" case.

- Ticket 019: result review, head 77394e9
- Verdict: ACCEPT — merge.
  - Every planned test is listed and green; 58 are new, which matches 463 → 521.
  - CI 44780304319 is green (test, e2e). I checked it myself.
  - The KEY red is the honest one the plan predicted: `duplicate_external_id` from the DB constraint, not a second copy. The restore and an empty `git status` are shown.
  - The balance check stayed exact, and both failing twins fire.
  - The fixture-only gaps are listed. Splitwise's real API has not been exercised yet.
- Worth remembering: an importer tested only against hand-written fixtures has met the real source only once its first real dry run happens. The REPORT must list each assumed response shape, so a mismatch on that run points straight to a new ticket instead of a quiet fixture edit.

- Ticket 020: plan review, head 7db9f8f
- Verdict: REVISE. Two items. (1) Add a dry run that writes nothing and reports counts and per-currency sums; production checks start by dry-running each real file. (2) Hash normalised values for the Revolut id and freeze the recipe in docs. Q1–Q4 are accepted. Posted as a COMMENT review because GitHub refuses request-changes on your own PR.
- Worth remembering: when the dedupe id leaves out the fields the parser is most likely to get wrong (fee, amount), a fix after the first real upload is skipped as a duplicate, and the wrong rows stay forever. A staging import with no delete needs a dry run before its first real file.

- Ticket 020: plan review round 2, head 26dfc75
- Verdict: ACCEPT PLAN. Both round-1 items are closed. The dry-run command reports per-currency totals and runs as production step 0 before any real stage. The Revolut id hashes canonical parsed values, and the recipe is frozen in ADR 002.
- Worth remembering: a dry run counts as a guard only if its numbers equal the real run's on the same file, including edge cases like in-file duplicates. Otherwise the operator compares against a number the real stage won't produce.

- Ticket 020: result review, head 200cac4
- Verdict: ACCEPT — merge. Every planned test is listed and green. The KEY red is shown: with the constraint removed, the second batch doubled, (7,7,0) instead of (7,0,7). The restore and an empty `git status` are shown. The dry run and the real stage agree on an in-file duplicate (3/2/1). CI 44784961702 is green (test, e2e), and I checked it myself. The approval was posted as a comment because GitHub refuses self-approval.
- Worth remembering: a parser that has only seen fixtures, writing to a table with no delete, is safe to merge only because its first real run is a dry run that writes nothing. The operator must not stage the first real file until the step-0 sums match the spreadsheet.

- Ticket 021: plan review, head 35bae6b
- Verdict: REVISE. Two items:
  - The history suggestion takes the preset from the expense and the params from the row. They can disagree after an expense edit, so read both from one record.
  - After a category change in the review list, the split label shown must be the split the tap creates. Today the server silently switches to the new category's default.
  - Q1–Q6 are accepted. Posted as a COMMENT review because GitHub refuses request-changes on your own PR.
- Worth remembering: on a one-tap screen, every input that can change server-side defaults (the category chip) must refresh what is displayed from the server. Otherwise the label and the money written diverge with no error. A suggestion's preset and params must come from one record, never stitched from two.

- Ticket 021: plan review round 2, head e7483fe
- Verdict: ACCEPT PLAN. Both round-1 items are closed:
  - History reads preset and params from the row, with a validity guard.
  - `category_splits` from one server rule makes the displayed split the sent split.
  - Watch item: going back to the suggested category on the chip must restore the suggestion's own triple, the same in TS and in the service.
- Worth remembering: once "what's shown = what's sent" rests on a server lookup table, every path through the chip, including changing back, needs one stated rule. Otherwise the label and the server's fill-in rule diverge on the round trip.

- Ticket 021: result review, head 4c2003a
- Verdict: ACCEPT — merge. Every planned test is listed and green, including both round-1 fixes and the change → change-back watch item. The KEY red (rule step removed → General) is shown with the restore and an empty `git status`. The preset tests went from 32 to 34 across the refactor. CI 44790461897 is green (test, e2e); the reviewer watched it. The approval was posted as a comment because GitHub refuses self-approval.
- Worth remembering: when a REPORT says CI is "pending", the reviewer closes that gap by watching the run before accepting. A local-only e2e config override (here the Chromium path) counts as proven only by the CI run that doesn't use it.

- Ticket 022: plan review, head c6f71c1
- Verdict: REVISE. Three items:
  - The trip breakdown route accepts `from`/`to`, but the service it calls is listed without dates. Either thread the dates through to the service and test it, or drop them from the route.
  - A date that does not parse needs a 400 code and a test.
  - Guest exclusion from Home must be tested for both guests: the one in Home and the one in the trip.
  - Q1–Q6 are accepted. Posted as a COMMENT review because GitHub refuses request-changes on your own PR.
- Worth remembering: when an API echoes its input (`from`/`to`) next to computed numbers, check that every service it calls actually takes those inputs. Otherwise the response states a range its totals don't respect, and an equals-the-service test can't catch it.

- Ticket 022: plan review round 2, head 032591d
- Verdict: ACCEPT PLAN. All round-1 items are closed. The dated trip breakdown goes through the service and is tested against the lines row. `invalid_date` is a 400 on every route. Guest exclusion is tested for the Home guest and the trip guest on every Home view.
- Worth remembering: a "guest shares absent" test proves nothing if its expected value comes from the same `profiles_only` filter under test. The expected totals must be built from the profiles' shares independently.

- Ticket 022: result review, head 60291bb
- Verdict: ACCEPT — merge.
  - Every planned test is listed and green.
  - The KEY red is shown: with the view forced to `lines`, the `spread` assertion failed on the `trip:2 Rome` row. The restore is shown.
  - CI 44793591746 is green (test, e2e). The reviewer checked it.
  - The guest-exclusion test uses hand-computed sums, not the `profiles_only` path it guards.
  - Posted as a COMMENT because GitHub refuses self-approval.
- Worth remembering: an "API equals service" test proves only the wiring. The guards that matter are the tests whose expected values come from outside the code under test: hand sums for guest exclusion, and the lines row for the dated trip drill-down.

- Ticket 023: plan review, head c7c2f60
- Verdict: REVISE. Four items:
  - Prove that font and radius tokens flow, not only `--brand-primary`, and replace `document.fonts.check`, which is true even when no face is declared.
  - Settle the Expenses hero and the `Amount` words against the "no copy change" rule.
  - Guard the generated icons and `offline.css` against going stale.
  - Make the literal guard catch named colours.
  - Q1–Q4 are accepted. Posted as a COMMENT review because GitHub refuses request-changes on your own PR.
- Worth remembering: a "one token file" ticket has a KEY test that overrides one token. That proves the mechanism only for that one name. Any theme key that refers to a token of the same name, and any asset generated from the tokens (icons, offline CSS), needs its own check, or it drifts silently.

- Ticket 023: plan review round 2, head ead7a20
- Verdict: ACCEPT PLAN. All round-1 items are closed:
  - The KEY e2e overrides colour, font and radius.
  - A real fonts-loaded check replaces `document.fonts.check`.
  - The hero card is an explicit exception on the existing balances endpoint.
  - The brand-asset stamp test is in place.
  - Named colours are caught by the guard.
  - Watch item: the REPORT must say whether `@theme inline reference` held or the renamed-key fallback was used, with `test_built_css_defines_no_token_twice` green on `dist`.
- Worth remembering: when an asset is generated from a source file, guard it with a stamp: a hash of each input, written next to the outputs and recomputed by a test. Its red proof should edit the source in both copies, so that only the stamp test goes red, not the copy test.

- Ticket 023: result review, head 3ce7659
- Verdict: ACCEPT — merge.
  - Every planned test is listed and green.
  - The KEY red is shown: a literal FAB class read `rgb(11, 111, 106)` instead of the override. The restore is shown.
  - `inline reference` works, and the built CSS defines no token twice.
  - CI 44800790627 is green (test, e2e). The reviewer checked it.
  - Open question 4 (Space Grotesk 700) was left unanswered. It is not blocking.
- Worth remembering: a "change one file, every page follows" claim is proven only by a runtime override that reaches every token kind, here colour, font and radius, plus a check that the build emits no second definition. A grep guard on source alone cannot see what Tailwind writes into `dist`.

- Ticket 024: plan review, head 30c7698
- Verdict: REVISE. Three items:
  - The KEY red proof is caught by `backup.sh`'s own archive check, not by the round-trip assertions. Each assertion (count and balance) needs its own red.
  - The plan doesn't define what happens when the rollback itself fails (log line, state, test).
  - `versionText` must pin a time zone and test a boundary instant.
  - Q1–Q6 are accepted, including auto-deploy from a host systemd timer. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: when a script under test validates its own output, a red that breaks that output fails at the script, not at the test's assertion. The red proof has to slip past the script's guards so the assertion that names the property is the one that fails.

- Ticket 024: plan re-review, head f22fbe3
- Verdict: ACCEPT PLAN. All three REVISE items are resolved: each KEY red reaches its own equality assertion, the failed-rollback path is defined (exit 2, tested), and the deploy date is pinned to UTC with a boundary test. Q1–Q7 are accepted.
- Worth remembering: a risky ticket's failure path also needs a defined "the recovery failed" state (log line, resulting state, exit code, test). Without one, the riskiest branch is the one nobody specified.

- Ticket 024: result review, head 84dbd3f
- Verdict: REVISE. Two items:
  - Add a REPORT table that maps each `docs/deploy.md` step in the ticket to the heading that covers it.
  - Show the TZ runs with commands and summary lines.
  - Accepted, not blocking: `pg_dump` 17 has never run, arm64 has never run, and `bootstrap.sh` has never run; the first-start production checks cover these. CI on head is green (test, e2e, images). Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: on an infra ticket whose real run belongs to the operator, the runbook is the deliverable that carries the risk. An acceptance line like "the doc covers every step" needs a step → heading map in the REPORT, just as a test needs its red.

- Ticket 024: result review, head 025252d
- Verdict: ACCEPT — merge. Both items from round 1 are resolved: the REPORT maps each deploy.md step to its heading, with new §11 holding the production checks and their expected numbers, and the TZ red/green runs are shown with commands. The delta was docs only. CI on 025252d was still running at review time; the Author's preflight must see it green. Posted as a COMMENT because GitHub refuses approval of your own PR.
- Worth remembering: when an acceptance line says the runbook covers the production checks, put the expected numbers in the runbook itself. Numbers that live only in the plan's checks table never reach the operator at the server.

- Ticket 025: plan review, head 07b1bf7 — Verdict: REVISE. Two items: (1) rollback can restore a stale `predeploy.dump` (fixed name, nothing proves it came from this deploy); needs a freshness guard + test with its own red. (2) `REGISTRATION_OPEN` is never shown reaching the backend container through compose; needs a rendered-config test. Q1–Q7 accepted. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: an automatic restore from a fixed-name backup file needs proof that *this* run wrote the file. A readability check (`pg_restore --list`) passes on last month's dump just as well.

- Ticket 025: plan review, head d5abc71. Verdict: ACCEPT PLAN (second round). Fixed: a sha marker ties `predeploy.dump` to this deploy, and rendered-Compose tests prove `REGISTRATION_OPEN` reaches the backend.
- Worth remembering: a rollback check that runs inside the newly built image can fail along with that image. Every such failure has to fall on the safe path (no restore, exit 2).

- Ticket 025: result review, head 14f88b3. Verdict: REVISE. One item: the spec's production checks (registration 403/201, 429 per IP, CET/CEST, LogConfig JSON, healthchecks event counts, predeploy.dump mtime, no `sharelo_failed_*`) must go into `docs/ops.md`/`deploy.md`, with a check → heading table in the REPORT. All tests are listed. All four reds are shown (KEY 1–3 + freshness), and the marker-image question is answered. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: the 024 lesson holds for every ops ticket. A Production checks section in the spec is not delivered until its expected numbers are in the runbook the operator opens at the server.

- Ticket 025: result review, head b941646. Verdict: ACCEPT — merge (second round). The result REVISE is fixed: the spec's production checks are now a check → command → expected table in `docs/ops.md`. Posted as a COMMENT because GitHub refuses approval of your own PR.
- Worth remembering: an ops ticket is finished when the operator's runbook holds the expected numbers. A spec section alone does not count. Ask for this at plan time from now on, so it doesn't cost a result round.

- Ticket 026: plan review, head 7537977. Verdict: REVISE. Four items:
  - Give one named red per DIFF section (count, year, balance) plus one for the exit code.
  - `SET TRANSACTION READ ONLY` in a nested atomic leaks into the caller's transaction, so test 4 needs a real transaction boundary and a write-after-check test.
  - The ops runbook needs the expected output of a clean run.
  - Explain how the KEY fixture's import gets past its own balance check.
  - Q1–Q3 accepted. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: "read-only by transaction" holds only when that transaction is outermost. Inside a savepoint, `SET TRANSACTION READ ONLY` outlives the block, so the test that proves it needs `transaction=True`.

- Ticket 026: plan re-review, head b56bf2e. Verdict: ACCEPT PLAN (second round). All four items are fixed: M1–M4 each have their own red, the clean-run numbers are in the ops runbook, the test 2 setup is asserted, and the read-only transaction is pinned by 4a/4b/4c.
- Worth remembering: round 1's "read-only leaks out of a savepoint" was wrong. Postgres restores the parent's `transaction_read_only` on RELEASE SAVEPOINT too, and the Author disproved the claim with a transcript. A reviewer claim about database behaviour needs the same evidence it asks of the Author, and here a pinning test (4c) settles it either way.

- Ticket 026: result review, head aa0dd5e. Verdict: REVISE. Two items. (1) The key-test proof describes the restores in prose only: show each M1–M4 diff line, `git checkout`, empty `git status`, and a final `1 passed`. (2) Plan change 4 (the `bad_map:` prefix on the `--map` error) contradicts spec §1's "today's messages": keep the message or update the spec. Everything else is evidenced, including 4a/4b/4c and the Future Flag Warning count going from 10 to 0. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: if a REPORT says "each block shows X", check that the blocks really contain X. A caption that describes evidence the transcript does not hold is words, not evidence.

- Ticket 026: result re-review, head 728d323. Verdict: ACCEPT — merge (round 2). The key-test transcript now shows the diff line, red, restore and clean status for each of M1–M4, plus a final green and the optional 4a red. The `--map` refusal keeps today's message, and spec §1 matches. Posted as a COMMENT because GitHub refuses to let you approve your own PR. CI must be green before merge.
- Worth remembering: when a REVISE offers "keep the behaviour or change the spec", keeping the behaviour (option a) plus an exact-string test for both callers is the cheaper and stronger close.

- Ticket 027: plan review, head 44137da. Verdict: ACCEPT PLAN (round 1). Q1–Q8 accepted (board order and the `/g/:id/insights` route listed as differences). To watch: the `recurring` filter splits a Home (date, member, category) cell in a foreign trip, so `fixed` gets rounded in a different place. Correct the spec, add a mixed-cell fixture and document it.
- Worth remembering: "a filter removes whole cells" is only true when the filter's field is part of the cell key. Check each new filter against the conversion granularity before accepting a claim that a figure agrees to the cent.

- Ticket 027: result review, head ce9a4fb. Verdict: REVISE. Three items:
  - Show the projection and per-day half-even fixtures with numbers, plus a red against half-up. The quoted "21 → 22" tie rounds the same under half-up.
  - Restore the N=1/N=2 query-count assertions so per-trip growth is guarded.
  - Show the key-test restore as real `git diff` / `git status --short` output.
  - The plan-review items are all done, and the screenshot figures reconcile. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: a "half-even, not half-up" test needs a tie whose floor is EVEN (x.5 with even x). A tie on an odd floor rounds up under both rules, so the test passes either way. Ask for the numbers, not the label.

- Ticket 027: result review round 2, head 199e288. Verdict: ACCEPT — merge, posted as a COMMENT because self-approval is refused. CI was still in progress, so the merge preflight must see `test`, `e2e` and `images` green first.
- Round-1 items closed with evidence: an even-floor tie for the projection (22.5 → 22) and for per-day (250.5 → 250), both red under half-up; exact N=1/N=2 query counts with the per-trip step; and a real `git diff` / `git status --short` restore.
- Worth remembering: a query-count test proves "bounded per trip" only when it measures at two values of N and asserts the step. A single N with a `≤` budget hides an N+1.

- Ticket 028: plan review, head 6042e20. Verdict: REVISE. Three items: (1) production checks 1–9 go into `docs/ops.md` as a check → command → expected table; (2) the verify-send throttle shares the reset bucket, so 5 "Send link" taps block a reset; needs a `kind` column and a pair test; (3) `send_test_email` has no request, so the logo/link origin is undefined. Q1–Q6 accepted. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: "the same table and limit" for two different actions means one action can use up the other's budget. A shared throttle needs a test that action A doesn't count against action B's limit.

- Ticket 028: plan review round 2, head 5aab27d. Verdict: ACCEPT PLAN. All three round-1 items are fixed: ops.md check table, `EmailRequest.kind` with separate budgets and pair tests, explicit `origin` with `send_test_email --origin`.
- Worth remembering: a management command that builds absolute URLs has no request. Its origin has to be named in the plan (a flag or one derivation) and tested, or the first real email ships with broken links.

- Ticket 028: result review, head 2454e36. Verdict: REVISE. Two items: (1) the key-test restores are prose only, so show each mutation's diff line, `git checkout`, the real empty `git status --short` and a final green; (2) no listed vitest shows the Settings verify banner absent for a verified profile or a guest. Optional: the banner copy ("…so you can reset your password") contradicts reset working for unverified accounts. Every planned test is listed, the four reds include the `kind` guard and the two-client session test, and production checks 1–9 map to ops.md rows. Posted as a COMMENT because GitHub refuses request-changes on your own PR.
- Worth remembering: the "restore shown, not described" gap has now cost a result round in 026, 027 and 028. Ask for the diff/checkout/status transcript format at plan acceptance, the way production checks moved into the plan after 025.

- Ticket 028: result review round 2, head 7cc3249. Verdict: ACCEPT — merge. Posted as a COMMENT because GitHub refuses approval of your own PR. Both round-1 items are closed with evidence: a real diff → red → checkout → empty status transcript for reds 1–4 plus a final `45 passed`, and `settings_banner_only_for_an_unverified_profile` with its own red. CI was in progress at review time, so the preflight must see test/e2e/images green.
- Worth remembering: Django's password-reset token hashes `last_login`, so any sign-in after the mail voids the link. The Author found this in the build and pinned it with a test. A token whose validity depends on mutable user state needs a test for each state change it hashes.

- Ticket 029: plan review, head 7f6c1ed. Verdict: ACCEPT PLAN (round 1). Q1–Q8 accepted. To close during the build: a test that a UTC month-end edit or delete lands in the Rome month; the warning colour token named (023 procedure if it is new); an `invalid_category` refusal/success pair; exact N=1/N=2 query counts; the restore shown as a diff/checkout/status transcript.
- Worth remembering: a "changes apply from the month they are made" rule keyed on a `deleted_at` timestamp is a timezone boundary in disguise. Ask for the UTC-month-end-equals-next-Rome-month test whenever a datetime decides a month.

- Ticket 029: result review, head 216de78. Verdict: ACCEPT — merge (round 1). Posted as a COMMENT because GitHub refuses approval of your own PR. The KEY red/restore transcript is real, at both 80 % and 100 %. Each plan-review item 1–5 is closed with its own evidence. The ticket and screenshot figures reconcile to the cent. CI was in progress at review time, so the preflight must see test/e2e/images green.
- Worth remembering: asking for the diff → red → checkout → status format at plan acceptance worked. This is the first result round since 025 with no REVISE on proof format. Keep asking for it at plan time, and ask for the `pytest` command line on every mutation, not only the first.

- Ticket 030: plan review, head 2278182. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Four items: (1) undo relearn can bring back a forgotten memory; (2) commit to the diff/pytest/red/checkout/status transcript format; (3) an ops.md production check for the backfill migration; (4, optional) pin how digit-bearing brands are keyed. Coverage of Scope/Acceptance is complete; the KEY test bites; Q1–Q4 accepted.
- Worth remembering: when a stored memory can be rebuilt from history (undo relearn, backfill), Forget must also mark that history as spent, or the next rebuild silently brings the memory back. Ask for a forget → act → rebuild test whenever a soft-deleted cache is recomputed from rows Forget does not touch.

- Ticket 030: plan review round 2, head 2b7cfe4. Verdict: REVISE, posted as a COMMENT because GitHub refuses request-changes on your own PR. Items 2–4 are closed. Item 1 is still open: `_relearn`'s boundary `expense.updated_at >= memory.created_at` drops the decision that created the memory (separate `auto_now` clock reads) and lets pre-Forget expenses that were edited later count again. Fix with a row → memory link, or one shared `decided_at`, plus two pair tests.
- Worth remembering: a boundary that compares two `auto_now` timestamps written in one transaction is not exact, because Django reads the Python clock at each save, not Postgres `now()`. `updated_at` also moves on unrelated edits. To mean "belongs to this generation", link the rows explicitly.

- Ticket 030: plan review round 3, head 8492aed. Verdict: ACCEPT PLAN. Round 2's item 1 is closed: the explicit `PendingBankRow.merchant_memory` link replaces the timestamp boundary, with the A/B and edited-pre-Forget pair tests. To watch in the build: "newest" for relearn and backfill is still `expense.updated_at`, which moves on unrelated edits.
- Worth remembering: asking for an explicit row → generation link closed a two-round timestamp argument in one step. When "which generation does this row belong to" decides correctness, ask for a link at the first REVISE, not for a better timestamp.

- Ticket 030: result review, head 8c12b61. Verdict: ACCEPT — merge (round 1). Posted as a COMMENT because GitHub refuses approval of your own PR. The REPORT shows four reds (KEY card-number step, rollback with `learn`, relearn by link, `decided_at` order), each as diff → command → red → checkout → empty status → green. The round-3 watch item is closed by `decided_at`. CI was in progress, so the preflight must see test/e2e/images green.
- Worth remembering: a watch item given at ACCEPT PLAN came back closed, with its own red, in the first result round. When a plan is accepted with a known soft spot, name the test that would pin it, and the build closes it without an extra round.

- Ticket 031: plan review, head 50b8667. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Items: (1) the top-shops visit count (share > 0) and the `?merchant=` list (every matching row) disagree on zero-share expenses; (2) expenses with an empty merchant key; (3) a trip linked by two Home profiles is counted twice; (4) exact N=1/N=2 query counts; (5) the half-even tie 49399.5 does not bite; (6) commit to the transcript format. Q1–Q4 accepted.
- Worth remembering: when a card count links to a filtered list, both must use the same predicate, including the "share > 0 for the counted members" condition. Ask for an equality test whose fixture holds a row that only one of the two predicates would keep.

- Ticket 031: plan review round 2, head 950a425. Verdict: ACCEPT PLAN (all 7 round-1 items closed: same predicate for card and `?merchant=` list with a guest-only fixture row, keyless shops excluded, one line per trip rule with summed shares converted once, exact N=1/N=2 query counts, even-floor half-even tie, REPORT red format, future-start and personal/guest tests).
- Worth remembering: when a service takes `today` from its caller, a timezone test only bites at the caller that calls `localdate()`, so drive it through the view and make the excluded date the UTC date that a UTC "today" would wrongly keep.

- Ticket 031: result review, head 7ef5d8a. Verdict: ACCEPT — merge (round 1). Posted as a COMMENT because GitHub refuses approval of your own PR. Four reds (KEY paused rule, even-floor half-even, Rome-vs-UTC end_date through the API, card/list predicate with a guest-only row) are each shown as diff → red → checkout → empty status → green. The fixture reconciles to 5,927.94 / 494.00. The plan-acceptance watch item (main group id from inside a trip) is closed in a vitest. CI `test` is green; e2e and images were still running, so the preflight must see them green.
- Worth remembering: the round-1 "card count and filtered list share one predicate" item came back as its own red (3 vs 2). When a card links to a list, ask for a red that fails on a row that one side counts and the other does not.

- Ticket 032: plan review, head 3d0a177. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Five items: (1) the KEY test's excluded row (31 Dec 23:30 Rome = 22:30 UTC) is 2024 on both clocks, so it needs a row whose Rome day and UTC day fall in different years, and the vitest needs a pinned TZ; (2) the search SQL functions must be schema-qualified so a `pg_restore` (search_path '') can rebuild the index; (3) NULL `notes` makes the search text NULL; (4) `?merchant=` keeps 031's predicate; (5) the transcript format and exact query counts at N=1/N=2 trips. Q1–Q4 accepted.
- Worth remembering: a date-boundary test bites on the timezone only if its fixture's instant falls on different days in Rome and in UTC. 23:30 Rome is the same day in UTC, so the boundary row has to be just after Rome midnight (00:00–01:00, or 02:00 in summer time).

- Ticket 032: plan review round 2, head 33dd8b0. Verdict: ACCEPT PLAN. All five round-1 items are closed: a Splitwise row whose Rome and UTC days are in different years, schema-qualified SQL functions with an empty-`search_path` REINDEX test, `coalesce`, 031's `merchant=` predicate in one place, and exact 11-query counts at N=1/N=40 plus a per-currency Home step. Watch: the migration-level mutations need a rebuilt test database.
- Worth remembering: a mutation inside a migration (an SQL function or an index expression) shows red only on a fresh test database. Ask that each such red names `--create-db` (or no `--reuse-db`) in its command line. Otherwise a reused database gives a false green.

- Ticket 032: result review, head f7f2a6e. Verdict: ACCEPT — merge (round 1). Posted as a COMMENT because GitHub refuses approval of your own PR. Six reds are each shown as diff → `--create-db` red → checkout → empty status → green: KEY a/b/c, Rome `presetRange`, accent, index expression, empty `search_path`. Query counts are 11/11 and Home 13/+0/+1. CI `e2e` and `images` were still running, and after the selector fix the full Playwright suite ran only on `preview`, so the preflight must see CI `e2e` green.
- Worth remembering: a mutation in a migration's SQL only bites if the test database is rebuilt, so ask for `--create-db` in every red that edits a migration. A reused test DB keeps the old function and shows a false green.

- Ticket 033: plan review, head 8a94064. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Five items: (1) the `bulk_create(ignore_conflicts)` claim cannot tell which rows this run inserted, so overlapping runs both send; (2) a subscription endpoint is any https URL, which lets anyone make the server send requests anywhere (SSRF); (3) no push timeout inside `on_commit`; (4) sign-out leaves the device subscribed to the previous profile; (5) commit to the transcript format. Q1–Q5 accepted.
- Worth remembering: "claim with ON CONFLICT DO NOTHING, then send" is idempotent only if the claim returns the rows it inserted (`RETURNING`, or `created` from `get_or_create`). Rows read back by key also include another run's claims, and a sequential run-twice test cannot catch that.

- Ticket 033: plan review round 2, head f9075d5. Verdict: ACCEPT PLAN. All five round-1 items are closed: a RETURNING claim, a push-host allowlist checked again at send, a 5 s timeout, unsubscribe on sign-out, and the transcript commitment. Build-time items: settle the contradictory weekly budget-month sentence, state the N × 5 s in-request worst case, and make budget claims need a subscription.
- Worth remembering: a server that POSTs to a URL supplied by a client is an SSRF surface even when the feature is "just push". Ask for a host allowlist that is checked both at storage time and again at send time.

- Ticket 033: result review, head 1124b2d. Verdict: ACCEPT — merge (round 1), posted as a COMMENT because GitHub refuses approval of your own PR. Four reds are each shown as diff → red → checkout → empty status → green: KEY hook, KEY actor exclusion, claim `RETURNING`, endpoint allowlist. All three plan watch items are closed, and CI test/e2e/images are green on 1124b2d. Before merge: open a follow-up for the flaky 032 trigram-index test.
- Worth remembering: a test that asserts a query plan (`EXPLAIN` uses index X) depends on table statistics, and autovacuum's auto-analyze on a timer turns it flaky. Ask plan-asserting tests to `ANALYZE` first, or to pin the planner settings that decide the plan, not only `enable_seqscan`.

- Follow-up (from ticket 033's result review, not fixed there): `backend/tests/test_api_search.py::test_search_uses_the_trigram_index` (ticket 032) is flaky. It asserts that `EXPLAIN` uses `expense_group_merchant` with only `enable_seqscan = off` pinned. Once `ledger_expense` has been ANALYZEd (autovacuum's auto-analyze runs on a timer during a long suite), the planner picks a nested-loop/pkey plan and the test fails. Repro: `ANALYZE ledger_expense` (or `ANALYZE`) before the test → red; `ANALYZE ledger_member` / `ledger_expensesplit` → green. It failed in 2 of 3 local full runs during 033, and CI can go red at random on any PR. Proposed fix (a ticket of its own): `ANALYZE` the fixture tables first and assert on a plan that holds with statistics, or also pin `enable_nestloop = off` in `_plan`. Needs a ticket from Kamran.

- Ticket 034: plan review, head 5337e72. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Five items: (1) the trigram-test fix (`ANALYZE ledger_expense` before EXPLAIN) is the documented 033 repro that makes the test red, so the assertion itself must change (e.g. pin `enable_nestloop`); (2) `e2e_prepare --workers` runs DROP DATABASE without a refusal pair; (3) the KEY red must force both the servers and `resetFixture` onto w0, and fail on the data, not on the barrier timeout; (4) name the retired CI e2e-job guards; (5) add a guest-session column to the non-group permission matrix. Q1/Q4/Q5 accepted; Q2/Q3 accepted only if a missed timing is reported as unmet Acceptance.
- Worth remembering: when a plan "fixes" a known flaky test, check it against the repro already in the REVIEW-LOG. Here the proposed fix was exactly the step that makes the test fail.

- Ticket 034: plan review round 2, head d51ec9d
- Verdict: ACCEPT PLAN (all five round-1 items closed; optional items taken)
- Worth remembering: a parallel-isolation test is only proof if the report shows the two halves really ran on different workers; a shared worker turns the barrier into a timeout even when green.

- Ticket 034: result review, head 580bb13. Verdict: ACCEPT — merge (round 1), posted as a COMMENT because GitHub refuses approval of your own PR. KEY isolation red is the row assertion with the halves on workers 0/1, both places forced onto w0. `make test` 40 s, `make e2e` 2.2× faster, 3× green. Open items for Kamran: laptop timings (unmet; waive or follow-up) and stored `merchant_key` values over 200 characters left as they are (follow-up).
- Worth remembering: `--reuse-db` with xdist plus `transaction=True` tests leaves a worker DB flushed for the next run. When a ticket asks for reused test databases, ask for 3 consecutive runs as proof, not one.

- Closed by ticket 034: the 033 follow-up above (flaky `test_search_uses_the_trigram_index`). The test now bulk-inserts 2000 unrelated expenses and runs a full `ANALYZE` before asserting both plans, so the assertion holds with statistics. `ANALYZE` alone (or with `enable_nestloop = off`) stays red on the 4-row fixture.
- Follow-up (from ticket 034's result review, not fixed there): stored `Expense.merchant_key` values of 201–300 characters (descriptions of 201–300 characters saved before 034) are not rewritten to the new `MAX_KEY_LENGTH = 200` cut. A new expense with the same long text gets the 200-character key, so such a shop can show on two lines in Insights → Top shops. Rare; fix if seen: a data migration `UPDATE ledger_expense SET merchant_key = rtrim(left(merchant_key, 200)) WHERE length(merchant_key) > 200`. Needs a ticket from Kamran.
- Follow-up (from ticket 034's result review, unmet Acceptance): `make test` / `make e2e` timings on Kamran's laptop (Docker) were not measured. `USE_DOCKER=1 make test` runs three `docker compose run --rm` at once (`make -j3`) and has never run. Kamran waives it or opens a follow-up after running `USE_DOCKER=1 make test` and `make e2e`.

- Ticket 035: plan review, head dd7b7c6. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Two items: (1) the preview balance check sums the file's own rows, so it only proves the file adds up to its Total row. It misses doubling when a person is remapped on re-upload (the hash uses member ids), rows edited in Splitwise, and soft-deleted imported rows. It must use the live DB `swcsv:` rows + the new rows. (2) Re-run the check after the writes inside the transaction, and name the concurrency guard. Q1 confirmed (payment from = positive → to = negative; the ticket's wording is backwards). Q2–Q7 accepted. Q8: not blocking; the Author opens the needs-operator issue for a real export during the build.
- Worth remembering: an import's "balances match" check proves nothing if it is computed only from the file being imported. It has to read what the group will actually hold after the import (existing imported rows + new ones). Otherwise a duplicate or a missing row shows ✓.

- Ticket 035: plan review round 2, head 2a2b4f3. Verdict: ACCEPT PLAN. Both round-1 items are closed: the balance check now reads the live `swcsv:<gc>:` rows plus the new rows; `only_ours` refuses and `deleted_here` needs `accept_deleted`; the import runs under a group-row lock with a DB re-check after the writes and `IntegrityError` → 409. Watch: check `name_taken` for "new" people in step 4, in preview and import, and add a race-test variant with a "new" person. As written, that loser gets `rows_not_in_file`, not the `name_taken` the plan claims.
- Worth remembering: when a plan describes what the loser of a race sees, trace the loser through the plan's own step order. Here the person is created after the checks, so the loser fails an earlier check than the plan says.

- Ticket 035: result review, head 48a6e24. Verdict: ACCEPT — merge (round 1), posted as a COMMENT because GitHub refuses approval of your own PR. The KEY red is shown both ways: payments as expenses → the settlement count fails; payments skipped → `balance_mismatch` naming the people. The round-1 remap guard is red only with both layers removed. The race test's `[new]` case → `name_taken`. Open: real export unverified (#49); CI `images` was still running, so the preflight must see it green.
- Worth remembering: a row key built from text that the source writes for you (Splitwise's "Alex paid Sam") changes when a person is renamed. Ask which fields of an import key the user really typed, and pin it with a rename fixture.
- Open (from ticket 035): the Splitwise CSV import has only been tested against hand-written fixtures. Issue #49 asks Kamran for one anonymised real export. Nobody should import real data before #49 is answered and the `docs/ops.md` 035 production checks give the expected numbers.

- Ticket 036: plan review, head 9ea5316. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. One item: the plan never says what an amount PATCH does to a solo-group expense that is not `personal`. Existing one-member groups become solo on deploy, and their `equal` rows only re-derive with a split body, which solo refuses. Optional: a stale solo sheet after a partner joins; the hero "same figure as Insights" wording. Q1–Q4 accepted.
- Worth remembering: when a ticket turns a computed property into a new mode ("solo"), ask what happens to the rows that existed before the mode did. Existing data switches mode on deploy, and the new rules must still let those rows be edited.

- Ticket 036: plan review round 2, head 1d8e844. Verdict: ACCEPT PLAN. Round-1 item closed: in a solo group, any amount-changing edit re-derives one payer and one split on the only member and sets `personal`. Optional items (stale solo sheet, hero wording) were taken.
- Worth remembering: a mode computed from data (`is_solo` = member count) has no migration to review, so the plan must say what each old row does under the new rules. Here that is legacy `equal` rows in one-member groups.

- Ticket 036: result review, head 6810a8c. Verdict: ACCEPT — merge (round 1), posted as a COMMENT because GitHub refuses approval of your own PR. The KEY red is 400 `payer_member is required` with the view/serializer fix stashed, then restored byte-identical. The legacy-`equal` and foreign-`exact` solo amount edits re-derive on one member (1234; 800), and `is_solo` costs 5/5 queries. CI `test`/`images` were still running, so the preflight must see them green. Optional: a test for the solo `/balances` redirect, and an ops.md count of the groups that turn solo on deploy.
- Worth remembering: a computed mode switches existing data at deploy with no migration to review, so the result review should ask for a production count of the rows that change mode, as it would for a data migration.
- Done at merge (036 housekeeping): both optional items — vitest `solo_balances_link_redirects_to_expenses` and `docs/ops.md` "Production checks after deploying ticket 036" (count of one-member groups before/after, split_type counts unchanged).

- Ticket 037: plan review, head c9105ce. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Five items: (1) the `reads_docs` audit clears its record per test, so module-level, conftest and session-fixture opens of docs are never caught; (2) `*.md` anywhere is docs-only, but nothing audits vitest or the build; (3) self-test steps can go red for the wrong reason (vitest's "No test files found" echoes the filter), and step 0's "exit 0/5" is impossible for vitest; (4) show that the e2e guard does not refuse its own `make e2e`; (5) `detect` on push says "everything" yet path-filters images. Q1/Q3/Q4/Q5 accepted, Q2 accepted subject to items 1–2.
- Worth remembering: a "this check can fail" self-test is only proof if it asserts on a sentinel that exists only when the planted error was really run. A runner's "nothing matched" output often echoes the filter, so a grep for the planted file name passes on the wrong red.

- Ticket 037: plan review round 2, head 6c46375. Verdict: ACCEPT PLAN. All five round-1 items are closed: windowed docs-audit attribution with pairs, root-only `*.md` plus a frontend scan, sentinel-and-count self-test steps, `e2e_prepare` before the servers, and push-diff rules per event. Build items: a failing `git diff` must fail `detect` (no `pipefail` under default `bash -e`); an unattributed outside-test open fails; step 0's serial pass must not exit 5.
- Worth remembering: a CI classifier fed by `git diff | script` turns a failed diff into an empty path list, and an empty list still writes every output key. So "all outputs written" checks pass while jobs are skipped. Ask for the diff's exit code to reach the step (`pipefail`, or the script runs git itself).

- Ticket 037: result review, head d61ecdc. Verdict: ACCEPT — merge (round 1), posted as a COMMENT because GitHub refuses approval of your own PR. KEY red: with the guard off, the `--collect-only` subprocess exits 0 instead of 4, then restore → clean → green. Real refusals are shown for `make test-backend` and for `e2e_prepare`. Selftest is 7/7 ok in CI. Docs-only run: 46 s. CI minutes per ticket: 32 → 14. Before merge: document the cloud-image `make install` workaround (`SETUPTOOLS_USE_DISTUTILS=stdlib`, `--ignore-installed cryptography`) in `docs/testing.md`. Open for Kamran (Q3): laptop vitest/Docker numbers.
- Worth remembering: a "could not verify / property of the image" note in a REPORT is still a trap for the next session if it lives only in the PR body. Ask for environment workarounds to land in `docs/` before merge.
- Done at merge (037 housekeeping): the cloud-image `make install` workaround (`SETUPTOOLS_USE_DISTUTILS=stdlib`, `--ignore-installed cryptography`) is documented in `docs/testing.md` "Cloud session setup".
- Open (from ticket 037, Q3): laptop vitest pool timings (row empty in `docs/testing.md` with the command) and `USE_DOCKER=1 make test` are not measured.

- Ticket 038: plan review, head c7019f4. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. One item: the `IntegrityError` → 409 backstop must cover only unique/exclusion violations (`23505`/`23P01`). CHECK, NOT NULL and FK violations are bugs and stay 500, logged at ERROR. The blanket `DataError` → 400 needs the same lens. Q1–Q5 accepted; Q2 (racing bank upload stays 201) must be listed in the REPORT as a deviation from the ticket's "rest 409".
- Worth remembering: an error-handler backstop that maps a whole exception class to a 4xx needs the same silent-failure lens as a blanket `ValueError`. Split the class by sqlstate into "a race with another writer" and "our bug", and only map the first one.

- Ticket 038: plan review, head ea30acc. Verdict: ACCEPT PLAN (round 2). Round 1 is closed: only `23505`/`23P01`/deadlock → 409 and only `22003`/`22001`/`22P02` → 400. Everything else stays a 500 at ERROR, with paired tests.
- Worth remembering: a narrowed backstop needs its "stays 500" side proven red too, and a value that overflows after conversion must be shown to reach SQL. If it fails in Python first, refuse it in the service.

- Ticket 038: result review, head b979480. Verdict: REVISE (round 1), posted as a COMMENT because GitHub refuses request-changes on your own PR. Three items: (1) the KEY red shown is the parser fix, not the route-table completeness guard the ticket names as KEY. It must be shown red with a route or param missing from the table. (2) The EUR→IDR post-conversion overflow test is green, but the layer that turns it into a 400 is not shown (`22003` vs Python). (3) Rule bodies are left without `BoundedDate`, so `recurring/` with a year-9999 date is a known 500 candidate.
- Worth remembering: when a ticket names its KEY as a *completeness* guard ("fails when a new route is added unlisted"), a red on one of the rows it sweeps is not the proof. Ask for the guard itself to go red with a row removed.

- Ticket 038: result review round 2
- Verdict: ACCEPT — merge (all round-1 items evidenced with red proofs)
- Worth remembering: 'no 500s' needs a route-table guard that fails when a new route or parameter is added unlisted, plus overflow cases that reach the database (currency conversion into large-unit currencies).
- Done at merge (038 housekeeping): REPORT/plan "Plan changes" item 1 now says rule bodies are bounded too (result review 1, point 3).

- Ticket 039: plan review, head ef21e4b. Verdict: REVISE (round 1). Three items: (1) the census's writable-field list per route must be checked against the request serializer or schema; (2) the shape guard must recurse into nested and array items; (3) the ExpenseSheet preview must show the same rate the service now keeps. Q1–Q3 accepted (Q3 subject to item 3).
- Worth remembering: a route registry is not a field registry. When a census sends "each field alone", the field list needs its own completeness guard, or the next new field is never sent alone and the census stays green.

- Ticket 039: plan review round 2, head 8dcf9c0. Verdict: ACCEPT PLAN. Round 1 is closed: the field registry comes from the request serializers, the shape guard recurses into nested items and refuses empty arrays, and the edit preview uses the stored `rate_used` with integer half-even `convertWithRate`.
- Worth remembering: when a frontend number must mirror a backend rounding rule, the test's expected values must come from running the backend function, ties included. A table typed by hand only checks that the two sides agree with each other's mistakes.

- Ticket 039: result review round 1, head bada0b0. Verdict: REVISE. KEY, D1-on-base, parity-from-Python and e2e evidence are good. Open items: (1) shop-rule `preset` alone is described as a 200 that keeps the stored params (plan change 5), yet the census runs it only as a refusal; (2) red proofs 2–4 have no command or per-proof restore; (3) the case counts in the REPORT don't match the pasted listing.
- Worth remembering: when a build-time plan change adds a success path, check the census has a 200 row for it. A field that appears only as a refusal leaves its documented success path untested.

- Ticket 039: result review round 2, head 6901c07. Verdict: REVISE. Round-1 items are closed (shop-rule kept-params 200 row + proof 7, full transcripts for proofs 2–4, counts match). Open: proof 7 plants its defect in `importers/api/views.py` (`changes.get("params", rule.params)`), which shows the shop-rule merge is still in the view. That contradicts "merge moved to `shop_rules.patch_rule`" (D3, rule 8).
- Worth remembering: read where a red proof plants its defect. The file it edits shows where the logic really lives, and that can contradict the REPORT's own summary.

- Ticket 039: result review round 3, head 586ccad. Verdict: ACCEPT — merge. The shop-rule merge is now in `shop_rules.patch_rule`. The view only adapts types (grep shows no stored-field fallback), and proof 7 is red when the service's `params` merge line is changed. CI on the final head is still owed at preflight.
- Worth remembering: once a red proof shows where logic really lives, the fix is to move the logic and plant the proof again in its new home. A rewritten summary is not enough.

- Ticket 040: plan review round 1, head 87f21f6. Verdict: REVISE. Two items: (1) Link writes the category's Shared split into merchant memory, and memory (`basis = history`) makes the shop bulk-eligible, so later rows get bulk-added with a split nobody chose; (2) state and test that each `resolve_many` row commits on its own (no outer atomic). Q1–Q5 accepted.
- Worth remembering: anything that writes into a "confident suggestion" source (rules, memory) also widens bulk accept. Check that every write path into that source records a user's real choice, not a default filled in for convenience.

- Ticket 040: plan review round 2, head c9659fd. Verdict: ACCEPT PLAN. Link learns only description + category and never creates a bulk-eligible memory. Each `resolve_many` row commits in its own outermost `atomic()`, guarded by `test_bulk_rows_commit_one_by_one`.
- Worth remembering: when a guard is checked in two places, the red proof only counts if the removed check is the one that actually refuses. A pre-filter that also refuses makes "remove the inner check" stay green.

- Ticket 040: result review round 1, head ca84fba. Verdict: ACCEPT — merge. Plan-named tests, KEY red (in-lock `possibly_recorded` re-check removed), full suite and e2e with screenshots are all in evidence. CI on this head is still owed at preflight.
- Worth remembering: a KEY red only counts when the REPORT also shows the removed check is the *only* one on the path (here: no pre-loop `bulk_eligible` filter in `resolve_many`). If not, a second check can hide the removal and the red cannot happen.


- Ticket 041: plan review round 1, head 6898729. Verdict: REVISE (posted as COMMENT). (1) `bkref:<format_id>:` ids re-key on format recreation and are excluded from `possibly_reimported`, so there is no net; (2) ignoring a sign inside a debit/credit column turns a refund into an expense; (3) the mapped re-upload→0-new acceptance is deferred to 042 without saying so. Q1–Q4 accepted.
- Worth remembering: when an id recipe has two branches (content hash vs bank reference), check the duplicate safety net covers both. A net scoped to 'content-derived ids' leaves the other branch bare exactly when the id's namespace (format pk) changes.

- Ticket 041: plan review round 2, head 5279492. Verdict: ACCEPT PLAN. Round 1 is closed: `bkref:` rows are flagged after a format is recreated, a mixed-sign debit/credit column refuses with `amount_mixed_signs`, and the mapped re-upload → 0 new is split explicitly (041 the ids, 042 the staging).
- Worth remembering: when a REVISE changes a rule, grep the plan for the old rule's wording (open questions, test names). Leftover text like "sign inside a column is ignored" turns into a test that guards the rule we just replaced.

- Ticket 041: result review, head 150f296. Verdict: ACCEPT — merge. KEY red shown (old grammar refuses "1.234,56"), the recreated-format flag is shown biting for both `bk:` and `bkref:`, `make test` is green and local e2e is 110 passed. Accepted gaps: production check 5's N is Kamran's pre-deploy measurement, and no real non-English export has been parsed (042 must parse one).
- Worth remembering: when a new refusal (byte-identical re-upload) breaks old tests that reused the same bytes, re-aiming each one to "same rows, different bytes" keeps its property, but the REPORT must name each test and its property, as this one did.

- Ticket 042: plan review round 1, head 5e66128. Verdict: REVISE (posted as COMMENT). Four items: (1) the header-row rule ("modal width") fails when the unused Dare/Avere side is blank, and the fixture fills it with `0,00`; (2) a format stored as `utf-8` from an ASCII-only file stops being recognised once a cp1252 accent appears, and the near match then names no columns; (3) the decimal guess prefers thousands=None, so next month's `1.234,56` fails with no Edit format route; (4) no 2 MiB limit on the sniff/preview/create/remap routes. Q1–Q3 and Q5 accepted, Q4 only with item 2.
- Worth remembering: a sniffer tuned on one sample stores what that sample *happened* to show (ASCII so utf-8, no ≥1000 amount so no thousands separator, `0,00` filling blanks). Ask for each guessed setting to be the most permissive one consistent with the sample, and for a fixture variant that lacks the lucky property.

- Ticket 042: plan review round 2, head 106197b. Verdict: ACCEPT PLAN. Round 1 is closed: the header rule handles a blank unused side, encoding is stored as `null` = decode chain, the near match always names a reason, thousands variants are guessed first with "Edit format" on recognised-format parse failures, and 2 MiB applies on every multipart route. Build items: show that `parse_cents` refuses non-3-digit thousands groups (`4.50` under `,`/`.`) and that the English guess is decimal `.`; fix the stale "`data` only for `bank_format_changed`" test line.
- Worth remembering: reordering a guess list to prefer the permissive variant (thousands separator first) moves the risk to the other locale. Ask which refusal in the parser keeps the permissive variant from matching the other locale's sample, and ask for that refusal to be tested.

- Ticket 042: result review round 1, head 918dbeb. Verdict: ACCEPT — merge. Plan tests are all listed and green. KEY is red with the server clean-preview guard removed (`formats.py:263`). `make test` is green and local e2e is 114 passed. The plan-review build items are closed (`4.50` refused under `,`/`.`; English guess is decimal `.`). Owed: CI `backend` green on 918dbeb at preflight.
- Worth remembering: a "must parse a real file" carried over from an earlier ticket can be handed to production checks only if the failure mode is loud. Here it is loud for unreadable lines (Save blocked) but silent for a wrong sign/side choice, so production check 3 (preview total = statement total to the cent) is the one that matters.

- Ticket 043: plan review round 1, head 14a8662. Verdict: REVISE (posted as COMMENT). (1) The plan lists FKs to Profile only. It has no inventory of FKs to User or of uploader/creator fields and no guard test for them, and it doesn't say what happens to the deleted uploader's pending bank rows in shared groups. (2) The KEY balances-unchanged test stays green against a bare `User.delete()`: it needs a me+guest group and a named planted defect. (3) Production check 2 changes the real household. (4) `grep -c '@'` counts lines. (5) CLAUDE.md "soft delete only" needs the ADR 012 exception. Q1–Q5 accepted.
- Worth remembering: when the FK under change is already `SET_NULL`, "balances before == after" is green for the naive implementation. Ask which realistic mistake (e.g. "solo = one profile" instead of "one member") the fixture makes red.

- Ticket 043: plan review round 2, head f2803c4. Verdict: ACCEPT PLAN (posted as COMMENT). All round-1 REVISE items are closed: the FK table and guard, the KEY fixture with its named planted defect, production checks off the household, the exact export grep, and the FACTS amendment.
- Worth remembering: a signed link that is single-use only because it compares against the current state ("o" == current email) comes back to life after an A→B→A round trip. A one-use stamp in the payload is what actually kills reuse.

- Ticket 043: result review round 1, head 862ccb2. Verdict: ACCEPT — merge (posted as COMMENT). The KEY delete red shows the me+placeholder group purged. The FK guard and the email KEY each have their own red. All plan tests are listed, and local e2e is 117 passed. Owed: CI `backend` green on 862ccb2 (local runs were on Python 3.11). Check 1's real-row count is left to the production checks.
- Worth remembering: for a data-guarantee KEY ("balances unchanged"), the red output should name the exact fixture group the planted defect destroys (here `Flat`). That shows the fixture was built to catch the realistic mistake, not only the naive one.

- Ticket 043: result review round 2, head 1a04d61. Verdict: ACCEPT — merge (posted as COMMENT). The post-ACCEPT CI red was a real race: an in-flight `/api/me` refetch overwrote the signed-out body after delete. It is fixed with `cancelQueries` before `setQueryData`, and the regression test is red without the fix. Owed: CI `backend` and `frontend` green on 1a04d61 before the squash.
- Worth remembering: any `setQueryData(meKey, signedOut)` without first cancelling in-flight `me` queries can be overwritten by a late refetch. Check the logout and guest sign-out paths for the same pattern.

- Ticket 043: result review round 3, head a5db753. Verdict: ACCEPT — merge (posted as COMMENT). The round-2 fix (`cancelQueries`) was incomplete. The real cause was the mounted Account page's signed-out `<Navigate to="/groups">` racing the sheet's `navigate("/login")`. The redirect now goes to `/login`, with a deterministic regression test that has a red proof, and CI is green on this sha. Owed: name a test for "guest on /login → /groups" or log the hop as unguarded.
- Worth remembering: when a fix for a timing race leaves CI red, look for a second writer of the same navigation or state. A page that stays mounted with its own redirect for the signed-out state competes with any imperative `navigate()` after sign-out or delete, so make both point to the same place.

- Ticket 043 (Author note at merge, per round-3 item 1): a guest session opening `/account` now hops to `/login` and relies on `Login`'s `hasAccess` redirect to reach `/groups`. No test guards that hop: `pages.test.tsx:guard_lets_guest_with_membership_through` covers `RequireAccess`, not `Login`. Unguarded until the follow-up on signed-out `/me` writers (logout, `lib/push.ts:signOut`, guest sign-out) adds it.

- Ticket 044: plan review round 1, head d33adc6. Verdict: REVISE (posted as COMMENT). (1) Switching the autodeploy gate to a no-DB `/api/health` lets a release with a broken DB pass health, undoing ADR 004. (2/3) The order of claim vs savepoint vs push is unstated for per-group isolation, and "the next run retries" is not true for the Monday-only summary. (4) `tick=True` at 23:59:30 makes the matrix flaky. (5) Backend `format_cents` is left out of the one money format. (6) The upsert guard misses chained/related-manager receivers. Q1–Q4 accepted.
- Worth remembering: a health endpoint built to skip host validation and the DB is a liveness check, not a deploy gate. A rollback gate must still prove the release can query its database.

- Ticket 044: plan review round 2, head 8f91691. Verdict: ACCEPT PLAN (posted as COMMENT). All 7 round-1 items are closed: the DB-querying deploy gate `/api/health?db=1`, the compute→claim→push→release order, Tuesday-only weekly retry, `tick=False` matrix + own midnight test, grouped push `format_cents`, the receiver-agnostic upsert guard, and production checks.
- Worth remembering: freezing time with `tick=False` removes midnight flakiness, but every auto-stamped timestamp in a test becomes equal. "Newest by created_at/decided_at" logic then turns into a tie, so watch for order-dependent tests under a frozen clock.

- Ticket 044: result review round 1, head bfb3e7a. Verdict: REVISE (posted as COMMENT). The KEY red, `make test` and local e2e (118 passed) are all shown. Three items: (1) class 10's `run_daily`/adoption row says "already isolated" with no test, and the adoption test the plan promised is missing; (2) about nine new tests (incl. `test_sheet_escape_calls_the_latest_on_close` and the frontend money-grouping test) have no red row; (3) class 13 does not name the `percentText` test or note that `rate_used` is not displayed.
- Worth remembering: in a sweep ticket with many classes, check the verdict table against every Scope sub-bullet, not only every class number. An "already isolated" note inside a fixed row can quietly stand in for the test that a sub-item was owed.

- Ticket 044: result review round 2, head a341b1d. Verdict: ACCEPT — merge (posted as COMMENT). All round-1 items are closed: class 10 run_daily/adoption tests are named or added with red proofs, every new test has a red-table row (plant, pair or self-test), and class 13 covers percentages and `rate_used`.
- Worth remembering: a "Scope item absent" row needs a test name like any fixed row, and pairs and self-tests must be labelled, not left out. When a REVISE round only reruns the changed tests, full-suite proof moves to CI on the final head at preflight.

- Ticket 045: plan review round 1, head d572750. Verdict: ACCEPT PLAN (posted as COMMENT). Build items: test (or drop) the exemption of deleted personal rows from `accept_deleted`; show the 50/50 pair is refused by the check on the mapped rows; post the #49 closing comment.
- Worth remembering: an Edge cases line that says a refusal no longer applies ("never needs the accept") changes behaviour. It needs a test pair like any new rule, or it ships unguarded.

- Ticket 045: result review round 1, head 8874aac. Verdict: ACCEPT — merge (posted as COMMENT). KEY red shown (035 `no_effect` skip planted → personal total 0 ≠ 3), `make test` green, local e2e 121 passed, all three plan watch points closed with tests. Owed: CI green on 8874aac, #49 closing comment, optional note on the `skip_personal` test-wrapper default.
- Worth remembering: when a new rule makes old fixtures need a decision, a test helper that defaults that decision ("skip every zero-net row") can quietly hide future cases. Prefer naming the exact rows the old tests decide (line 8), so a new one fails loudly.

- Ticket 045 (Author note at merge, per result-review item c): the 035 test wrappers (`skip_personal` in `test_importers_splitwise_csv_import.py` and the `post` helper in `test_api_splitwise_csv.py`) skip EVERY zero-net row of the uploaded file by default, not only Haircut (line 8). Today Haircut is the only such row in `home*.csv`, so nothing else is skipped. A future zero-net row added to those fixtures would be skipped silently by these tests; narrow the default to `{"8": "skip"}` when such a row is added (or earlier, in a follow-up).

- Ticket 046: plan review round 1, head 8989e7f. Verdict: REVISE. Finding: a balance check that has "not compared" lines must still refuse when nothing in the target currency was compared; otherwise choosing another currency bypasses the check. Also: no third-party fetches inside an open transaction, and Cloudflare's ~100 s limit comes before any gunicorn timeout.
- Ticket 046: plan review round 2, head a537876. Verdict: ACCEPT PLAN (after 1 REVISE). Finding: an "idempotent, just preview again" recovery has to hold for the default target too. A lost answer on a new-group import makes the next preview fail with rows_in_other_group, not nothing_new.
- Ticket 046: result review round 1, head 8ee0cb8. Verdict: REVISE. KEY red, make test and e2e 123 are all shown. Four gaps: the `balanceStatusLabel` vitest the plan named is missing; the `splitwise_http` re-aim of the command tests is silent although those test files are untouched; the CSV confirm UI has no frontend test; the preview's unknown-categories count and foreign flag have no evidence. Finding: when a plan says "existing tests X are re-aimed" and the diff leaves X untouched, either the re-aim was not needed or a test now guards a code that no longer exists. The REPORT must say which.
- Ticket 046: result review round 2, head 70f7352. Verdict: ACCEPT — merge (after 1 REVISE). All four gaps from round 1 are closed with listed tests; CI green on the final head is owed at preflight. Finding: "the page hides zero counts" is the kind of fact that explains a screenshot missing a line. Ask for it, together with a test that renders the non-zero case, rather than accepting the screenshot alone.

- Ticket 047: plan review round 1, head ab683de. Verdict: ACCEPT PLAN (posted as COMMENT). The root cause was reproduced with the real v0.2.33 binary as PID 1: a bare `argv[0]` is resolved against the working directory, so the reaper's re-exec fails. Both fixes are kept (absolute CMD + `init: true`). The KEY is a CI smoke test with a red/green commit pair.
- Worth remembering: a container smoke test that bind-mounts host directories can pass only because Docker created them as root on the CI runner. The test has to recreate the server's ownership, or it proves nothing about the server.
- Ticket 047: result review round 1, head d5a5e07. Verdict: ACCEPT — merge (posted as COMMENT). The KEY CI smoke has a red/green pair (red `restarting 11` + `Failed to fork exec`; green `running 0` + 130707-byte backup), and every job is green on the final head. The `run_guard` client-backend filter was added as a justified plan change, guarded only by a static query pin. The server fix still depends on Kamran's manual first deploy and the `cron` production checks.
- Worth remembering: a KEY test may be red on more than the one assertion the plan named when every red assertion has the same root cause. Loosening the second assertion to get a "clean" single red would weaken what the green run proves.
- Ticket 047 (Author note at merge, per result-review item 1): `sharelo/run_guard.py` now counts only `backend_type = 'client backend'` sessions (an autovacuum worker refused a free e2e worker database on CI). `test_run_guard.py::test_guard_counts_only_client_sessions` is a STATIC pin of the query text, not a behavioural guard: it has no red row from a real background worker. The real-second-run refusal stays guarded behaviourally by `test_e2e_prepare_refuses_while_a_worker_database_has_sessions`.
- Ticket 048: plan review round 1, head 0fbe2ee. Verdict: ACCEPT PLAN (posted as COMMENT). Watch: a KEY red shown for both the stubbed `_open` test and the on-the-wire test; the 120-char log cut proven without the key leaking; the REPORT line asking Kamran to check on the server.
- Worth remembering: a test stub that records the `Request` before urllib's opener runs cannot see the headers urllib adds by default (the `Python-urllib` User-Agent). Header guarantees need one test at the wire (handler) level.
- Ticket 048: result review round 1, head d3f38d1.
- Verdict: ACCEPT — merge (posted as COMMENT). The real-API proof is Kamran's post-release check on the server (groups listed on the import page).
- Worth remembering: redact a secret BEFORE truncating a logged body. Cutting first can leave a fragment of the key that the redaction no longer matches. The plan's `read(120)`-then-redact order was wrong, and the build fixed it. Plan deviations like this belong under "Plan changes" even when they are improvements.
- Ticket 048 (Author note at merge, per the result review): plan change not listed in the REPORT — the plan said `exc.read(120)` then redact; the build reads at most 4096 bytes (`client._READ_BODY_BYTES`), redacts the key, THEN cuts to 120 characters (`LOG_BODY_CHARS`), so the read stays bounded and a key straddling the cut leaves no fragment. `docs/specs/048.md` updated to match.
- Ticket 049: plan review round 1, head 466491a. Verdict: REVISE (posted as COMMENT). (1) Manual rates go into the global, group-less `ExchangeRate` table and stop the secondary source from ever filling that day (DO NOTHING + "any source" counts as present). (2) No overall deadline on network calls inside a request (20 s/day × 5 rounds ≈ Cloudflare's 100 s). (3) A VND-currency group never gets its own rates, so Home analytics still raises `no_rate`. Q1–Q3 and Q5 accepted; Q4 accepted only with the deadline.
- Worth remembering: a "manual fallback" written into a shared reference table is a global write with a lower trust level. It must rank below every automatic source and be replaceable by one, or a single typo or outage becomes permanent for everyone.
- Ticket 049: plan review round 2, head 76daae5. Verdict: ACCEPT PLAN (posted as COMMENT). All round-1 items are closed: precedence ecb > secondary > manual with manual rows replaceable, a 30 s rate-fetch deadline per request, `for_home` group-currency days reported as non-blocking `home_rates_missing`, and `missing()` through `rate_resolver`.
- Worth remembering: a "deadline" built from urllib timeouts bounds each socket read, not the whole download. A large file (ECB `hist.xml`) needs a chunked read that checks the deadline between chunks, or the budget can be exceeded without any single timeout firing.
- Ticket 049: result review round 1, head 4424c10. Verdict: ACCEPT — merge (posted as COMMENT). All plan tests are listed. The KEY is red with the fixed-rate rule removed (`no_rate` BGN 2026-01-15), the deadline test is red with its check removed, local e2e is 124 passed, and build items a–c are closed. Owed: CI `backend` green on 4424c10, and the nine fixed euro rates confirmed against the published values.
- Worth remembering: a test that pins constants against literals in the same test ("is a published rate") only catches an edit, not a wrong value. For irrevocable money constants, the evidence is the value list checked against the source, in the REPORT or the log.
- Ticket 049 (Author note at merge, per result-review item 2): `rates.EURO_CONVERSION_RATES` was checked value by value against the ECB's euro page (https://www.ecb.europa.eu/euro/intro/html/index.en.html, "irrevocably fixed conversion rates" and "Joining the euro area" years, read 2026-12-05): BGN 1.95583 (2026), HRK 7.53450 (2023), LTL 3.45280 (2015), LVL 0.702804 (2014), EEK 15.6466 (2011), SKK 30.1260 (2009), CYP 0.585274 (2008), MTL 0.429300 (2008), SIT 239.640 (2007) — all nine equal the code, each valid from 1 January of that year. Optional items 3 (DB default + CheckConstraint on `ExchangeRate.source`) and 4 (preview counts read 0 while `rates_missing` stands) are not done here; candidates for a follow-up.

- Ticket 050: plan review round 1, head 5c5effb. Verdict: ACCEPT PLAN (posted as COMMENT). Watch: `invalid_request` tests for malformed `{"profile": …}` values, a visible "remembered" marker for CSV name-keyed account pre-selections, the new GET in the 034 non-group permission matrix + `PARAM_ROUTES`, and the KEY red with its exact assertion.
- Worth remembering: a memory keyed by a display name (CSV route) brings back the guess that the plan refused to make for first-time matches. Same-named strangers get the remembered account, so the pre-selection has to be visibly marked as remembered.
- Ticket 050: result review round 1, head b673cdd. Verdict: ACCEPT — merge (posted as COMMENT). The KEY is red with the account branch planted as `new` (Bea's member `profile_id None`). Plan watch points a–d are closed, `make test` is green and local e2e passed 125. Owed: CI green on b673cdd, and a Plan-changes line for the untouched `test_api_splitwise_import.py`.
- Worth remembering: `ledger_exchangerate` survives `e2e_reset`, so a spec that needs a typed rate passes or fails depending on which spec ran before it on that worker. Changing a journey to avoid that leaves the leak in place for the next rate-dependent spec. Fix the reset rather than the journey.
- Ticket 050 (Author note at merge, per result-review items 2–3): `docs/specs/050.md` Plan changes item 6 records that `test_api_splitwise_import.py` was not touched (the view coverage is in `test_importers_splitwise_person_map.py`). Follow-up, not done here: `ledger_exchangerate` survives `e2e_reset` (`e2e_reset.py` only resets GBP/USD), so a spec that needs a typed rate (049's Hanoi VND) depends on spec order within a worker; reset rate rows written by e2e runs (e.g. delete `source=manual` rows) in their own ticket.

- Ticket 051: plan review round 1, head bbcd18d. Verdict: REVISE (posted as COMMENT). (1) The Splitwise "why it differs" list is gated on a new in-currency comparison, but the user saw a converted number (BGN 0.00 vs −6.20). If conversion rows are already imported, the list is empty in production while the assumed-shape fixture passes. (2) Join/claim/add_profile_member can race a main-group change and leave a link to the old main. (3) Moving inactive links too is a silent widening of "active GroupLinks".
- Worth remembering: when a ticket quotes a number from a screen, the plan must say which units and which code produced it before building a fix keyed on a different number. A fixture built from the assumed shape proves nothing about the screen.
- Ticket 051: plan review round 2, head f9d683b. Verdict: REVISE (posted as COMMENT). Round-1 items 2–6 are closed: the profile-row lock covers every link path, Home reads filter on `profile__main_group`, and moving all links is recorded in ADR 016. Item 1 is open: listed Splitwise conversion rows carry their own currency (EUR), not X (BGN), so they cannot sum to `in_currency_cents`. `unexplained` is filled only when the list is empty, and K3's single row "+12.13 BGN / −6.20 EUR" has a shape the API cannot return (one `currency_code` per expense).
- Worth remembering: an "exact decomposition" whose identity holds by definition (shown = rates − ref(in_currency)) proves nothing about the listed rows. The rows themselves need a stated conversion into the line's unit and a residual that is always computed.
- Ticket 051: plan review round 3, head 7516929. Verdict: ACCEPT PLAN (posted as COMMENT).
- The Splitwise explanation now always carries a residual: `unexplained = in_currency − Σ x_cents`. Conversion rows in another currency are listed with `x_cents = null`. Both identities are asserted, and a partial-cover test pins the residual.
- Worth remembering: when the source data cannot express an amount in the needed unit, the plan should say so and show the gap as its own line. A fixture with a shape the API cannot return only hides the gap. The production expectation moved from "0 unexplained" to "+12.13 BGN unexplained, with conversion rows named".
- Ticket 051: result review, round 1, head 008fab1. Verdict: REVISE (posted as COMMENT). K1–K3 each have a real red, including the 60/61 boundary and residual mutations. Every named test is listed, make test is green and local e2e passed 132. Open: K4 (e2e) has no red. `by=day` over 60 days answers `total_cents: 0` for a group that has spending. The head that make test and e2e ran on is not stated, and a frontend file changed after the cited CI run.
- Worth remembering: "rows are empty, so the total is 0" turns "not computed" into "nothing spent". When a report deliberately withholds rows, its total must be null or the real figure, never a derived zero.
- Ticket 051: result review, round 2, head e58d154. Verdict: ACCEPT — merge (posted as COMMENT). K4 is red under two mutations, `total_cents` is the real span total (red-proven), and the suite and e2e ran on the final code head 400a268.
- Worth remembering: when a review fix reverses a recorded plan change, update that plan-change entry too. Spec line 431 still said `total_cents = 0` after the code and api.md had moved on.
- Ticket 051 (Author note at merge, per the result review): `docs/specs/051.md` plan change 4 and the REPORT now say by=day over 60 days answers `total_cents` = the span's real total with `rows: []` and `per_day_cents: null`. Production checks still open: Splitwise conversion marker Q1 (expected +12.13 BGN unexplained with a conversion row listed) and the partner's flow (`docs/ops.md`). Follow-up not done here: hide the group scope's compare chip when the previous period has no expenses (a trip compared with the month before it began).

- Ticket 052: plan review round 1, head 73a95ca. Verdict: REVISE (posted as COMMENT). Three gaps: (1) edit has no entry point in 052, so a desktop row tap would open the phone sheet or nothing; (2) the viewports of the `isolation`/`served` Playwright projects are not stated, so existing specs may render the desktop shell; (3) the same-body guard has to cover all six split types plus foreign currency, solo and PATCH. Q1–Q6 accepted.
- Worth remembering: a "phone unchanged" promise is about viewports, not about which project is named "phone". Every e2e project that runs at ≥ the breakpoint silently switches layout, so the plan has to list each project's viewport.
- Ticket 052: plan review round 2, head 01e8e42. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a guard that compares two UIs' request bodies proves nothing until it is shown red by changing one side's body path. Ask for that red in the REPORT.
- Ticket 052: result review round 1, head 03a6ca1. Verdict: REVISE (posted as COMMENT). The KEY and the parity guard are red-proven, make test is green, and local e2e passed 143. Open: (1) the panel ships an "Equal among some" (subset) split that is in neither the plan nor the parity cases; (2) the suite and e2e ran on d17ce4d + working tree, and the tidy commit then touched App.tsx and Expenses.tsx; (3) only 5 of the 33 differing phone PNGs were inspected, and "skeleton vs loaded" was accepted as timing.
- Worth remembering: a parity guard is only as complete as its case list. Check the shipped UI (screenshots) for options that the case list and plan do not name; an extra money option slips past a guard that is red-proven on other cases.
- Ticket 052: result review round 2, head aecd693. Verdict: ACCEPT — merge (posted as COMMENT). Equal-among-some parity red-proven; make test + make e2e (143) on code head da3b696, the last commit is docs only; all 40 differing phone PNGs classified against a develop-vs-develop control run.
- Worth remembering: when the environment cannot reproduce committed screenshots, the reference is a second run of develop (here 27/101 PNGs differ run to run), not the committed files. Only differences beyond that noise count as evidence of a change.
- Ticket 052 (Author note at merge, per the result review): the building blocks `DataTable`, `EditableCell`, `FilterBar` and `CategoryCombo` have vitest coverage only; 053 is their first real screen and its e2e must drive them. The committed phone PNGs cannot be reproduced in the cloud Chromium (114 differ on unchanged develop); 052 compared against a develop baseline + develop control run instead (`docs/specs/052-phone-screenshots.md`), and left the committed phone PNGs untouched.

- Ticket 053: plan review round 1, head 3f39d16. Verdict: REVISE (posted as COMMENT). Open: (1) `resolve-chosen` accepts every row, which bypasses the 040/041 duplicate re-check inside the row lock (needs an explicit per-item `add_anyway`); (2) the footer's "my share" comes from the household `our_share_cents`; (3) Home bulk is undefined; (4) inline amount edit has no refusal for multi-payer rows or recurring rules; (5) no solo refusal test. Q1–Q8 accepted.
- Worth remembering: when a table lets a person choose for many rows at once, "included" is not consent to a flag that appeared after the read. A per-read warning must be re-checked at write time unless the request names the rows it overrides.
- Ticket 053: plan review round 2, head 07027a2. Verdict: ACCEPT PLAN (posted as COMMENT). All five round-1 points are fixed, with each refusal paired with a passing test.
- Worth remembering: when a duplicate check is added to a shared service function (`resolve_row(check_flags=)`), it must be opt-in per caller. Otherwise the explicit single-row "Add anyway" path breaks without anyone noticing.
- Ticket 053: result review round 1, head 6515959. Verdict: REVISE (posted as COMMENT). Both KEYs (backend `check_flags=False`, e2e phone page at desktop width) are red-proven, every plan test is listed, and the watch points are closed. Open: the code head of `make test`/`make e2e` is not stated (e2e specs changed after the last app commit), "CI green on this head" is false while CI is still in progress, and the vitest KEY half's red is described, not pasted.
- Worth remembering: a "green on this head" CI claim written into the REPORT before the final push goes stale with the push. Cite the run id and sha, never "this head".
- Ticket 053: result review round 2, head 7a810ba (code head f530341). Verdict: ACCEPT — merge (posted as COMMENT). `make test` and `make e2e` are pinned to f530341 with dirty=0 in one log. CI run 48321766227 on f530341 succeeded. The vitest KEY red is pasted with its mutation and restore.
- Worth remembering: "proved red by the slice's builder" is hearsay. A KEY's red must be pasted by whoever writes the REPORT, with the command, the mutation and the restore, just as for every other KEY.
- Ticket 053 (Author note at merge, per the result review): optional items taken except the sticky table header under the bank summary bar (needs the shared 052 `DataTable` scroll container) and a visible placeholder/label for the bulk bar's category field — both follow-ups. The phone-PNG comparison was made on the full run before f530341 (that commit changed only a desktop footer class and an e2e scroll): 178/206 byte-identical, the rest anti-aliasing, the random share link, or timing (one re-run pixel-identical).

- Ticket 054 (Author note, result review round 1 optional 3): flaky e2e outside this ticket. `desktop-tables.spec.ts › test_bank_review_200_rows_one_table_bulk_category_import` (053) timed out after 5 s waiting for `import-result` after a 200-row `resolve-chosen` import, under 2 workers on a 4-core cloud box (first full `make e2e` of 054 on db8572b). It passed alone in 9.0 s and in the next full run (159 passed). Follow-up: give that assertion a longer timeout, or make the import faster, before it fails a REPORT again.
- Ticket 054: plan review round 1, head faaf540. Verdict: REVISE (posted as COMMENT). (1) The desktop-only Range period has no defined URL or `usePeriod` parsing, so a resize or shared link to the phone silently shows a different period. (2) Fixed vs flexible is exempted from "clickable numbers" as having "no filter", although `source=recurring` exists. (3) Year-over-year columns and the trip panel don't open their expenses. Q1–Q4 accepted.
- Worth remembering: when one layout adds a new value to URL state that both layouts share (a period kind), the other layout must parse it or show a visible fallback. Otherwise "resize keeps the URL" keeps the URL but changes the numbers.
- Ticket 054: plan review round 2, head 3e53c0b. Verdict: ACCEPT PLAN (posted as COMMENT, after 1 REVISE). The range URL is parsed only in `usePeriod`, and the phone shows a visible fallback. Fixed opens `source=recurring`, and a source-scan guard keeps that set equal to the expenses with a `recurring_rule`. Year columns and the trip panel open their expenses.
- Worth remembering: a link from a derived figure to a list filter is only exact while the two predicates name the same set. Make that equality a guarded test (here, "only `generate_due` writes `recurring_rule`") instead of a sentence in the plan.
- Ticket 054: result review round 1, head db8572b. Verdict: REVISE (posted as COMMENT). Vitest/pytest listings, the vitest KEY red/restore and the screenshots are complete; the Playwright tests behind three Acceptance lines (first viewport, desktop = phone KEY, drill-down totals) are shown only inside the aggregate `159 passed`.
- Worth remembering: when an Acceptance line is "(e2e)", the REPORT needs that spec's own per-test ✓ lines from the final code, not only the suite total; and a KEY's restore needs its own green line in each runner it was proven red in.
- Ticket 054: result review round 2, head ca156c2 (code head db8572b). Verdict: ACCEPT — merge (posted as COMMENT, after 1 REVISE). The per-test Playwright lines for `desktop-insights.spec.ts` (7 passed) are pasted. They ran on a `frontend/dist` rebuilt from the restored code, so they double as the e2e KEY's green after the restore.
- Worth remembering: for an e2e KEY against a built bundle, the restore only counts if the dist was rebuilt after the mutation was reverted. Say "dist removed and rebuilt" next to the green line.
- Ticket 055 (Author note, result review round 1 point 3, at Kamran's request in PR #80): `desktop-tables.spec.ts › test_bank_review_200_rows_one_table_bulk_category_import` (053) gets an explicit `{ timeout: 30_000 }` on its `import-result` "200 added" assertion and logs the import time. 200 rows are committed one per row (`resolve_chosen`); the default 5 s failed in 054's first full run and in 055's full run and on `origin/develop` 9e56ed6 alone. The property guarded is unchanged (all 200 rows imported, 50 with Groceries); only the wait is longer. Closes #81.
- Ticket 055: plan review round 1, head e44b557. Verdict: ACCEPT PLAN (posted as COMMENT). Q1–Q5 accepted. Watch: the new `nets_for_members` (balances for the groups overview) must agree with `net_balances` in a test that includes soft-deleted expenses and settlements, twin pairs and `personal` rows.
- Worth remembering: an Acceptance check that already passes on develop (no bottom nav on desktop) is not a KEY. Pair it with a positive marker and a route-list completeness guard so that it can go red.
- Ticket 055: result review round 1, head e3d05a6 (code head 55b6699). Verdict: REVISE (posted as COMMENT). The e2e KEY is red-proven and restored, every plan test is listed, all screenshots are present, and the watch points are met. Open: the head that make test, e2e and the KEY ran on is unstated (ruff format touched balances.py after the code), "CI success" is claimed while run 48342296486 is still in progress, and the 053 200-row e2e timeout has no follow-up ticket.
- Worth remembering: a "format only" commit (ruff format) after the test run is still a code commit. The run line has to name a sha at or after it.
- Ticket 055: result review round 2, head 75f4b15. Verdict: ACCEPT — merge (posted as COMMENT). Every run names its sha and has a clean tree. CI run 48521371913 on 75f4b15 succeeded. The 053 200-row timeout reproduced on develop 9e56ed6 and is fixed here with a 30 s wait (#81 closed by this PR).
- Worth remembering: a longer e2e wait is acceptable only when the REPORT shows the measured time (3,996 ms) and the assertion's content is unchanged. A longer wait with no measured time hides a slowdown.

- Ticket 056: plan review round 1, head d9389c0. Verdict: ACCEPT PLAN (posted as COMMENT). Q1–Q7 accepted. Watch: separate CSV/command import tests, the hide route in the 034/038/039 guards, and a type tag for a non-main `home` group.
- Worth remembering: when a type value is shown "only via" a special tag, check every way that value can sit on a row without the tag (here, the old main after make-main). Otherwise the row silently shows no type.
- Ticket 056: result review round 1, head bdf8e16. Verdict: REVISE (posted as COMMENT). The KEY is red-proven on both edges, every plan test is listed, all 18 screenshots are present, and watch points 1–3 are met. Open: no sha on the make test/e2e/KEY runs, CI run 48581668872 not yet finished, no desktop e2e evidence that the main group stays first under a filter, no git status after the frontend KEY restore, and spec plan-change #5 lists only the vitests while the REPORT lists only the e2e specs.
- Worth remembering: when the REPORT and the spec both list "plan changes", compare them item by item. The spec is the durable record, so a change named only in the PR body is lost at merge.
- Ticket 056: result review round 2, head bebf813. Verdict: ACCEPT — merge (posted as COMMENT). All six round-1 items are closed: runs pinned to the sha on a clean tree, CI 48582713802 success, the desktop e2e asserts main-first under a filter, the spec lists all six re-aimed tests, and a 056 ops check has expected values.
- Worth remembering: an ops check that compares stored data with a service rule (`kind != default_kind(g)` → `[]`) is sound only when the rule covers the special case the migration gave the data (main group → home). Check that the rule includes it before accepting "expected []".

- Ticket 057: plan review round 1, head 8954155. Verdict: REVISE (posted as COMMENT). Open: (1) the single-line Notes cell editor silently drops newlines on save; (2) the shared payer-body fixture is "written and compared" by the same vitest, so it cannot go red; (3) the slider's equal/null bounds and negative amounts are undefined. Q1–Q4 accepted; moving the KEY to pytest is justified.
- Worth remembering: a cross-runner fixture that a test both writes and compares is a mirror, not a guard. Regeneration must be an explicit opt-in that `make test` never sets.
- Ticket 057: plan review round 2, head 7e34f79. Verdict: ACCEPT PLAN (posted as COMMENT). All five round-1 items are closed: a multiline notes editor, a compare-only fixture behind `UPDATE_FIXTURES=1`, the slider edges, fold collation, and split + category + date.
- Worth remembering: an inline editor must be able to hold everything the field can hold (a single-line input on a multi-line field rewrites data without anyone noticing). Check the editor kind against the field's real domain.
- Ticket 057: result review, head e202092. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when an inline editor makes a cell editable, every spec that clicked that cell "to open the row" silently changes meaning. 057 found two such specs and moved them to a cell that is still plain (My share), keeping the "row click opens the panel" guard.

- Ticket 058: plan review round 1, head 022f7d7. Verdict: REVISE (posted as COMMENT). (1) The merge scope "Home = main + actively linked groups" also re-files shared trips that sit in another household's Home. (2) No guard that every FK to Category has a merge decision. (3) The count-then-update stale check races with inserts. (4) The category write-route guard misses `set_category` and the map-keyed category-defaults body. Q2–Q4 accepted; Q1 accepted with point 1.
- Worth remembering: "scope = my household's Home" is not "only my household's rows" whenever a linked group is shared. Every write scoped by Home links must exclude, or name, the groups another household also links.
- Ticket 058: plan review round 2, head af777d9. Verdict: ACCEPT PLAN (posted as COMMENT). All four round-1 points are fixed: the merge scope leaves out groups shared with another household and the preview names them; `MERGE_POLICY` + an FK guard; only the locked, counted ids are updated; the write guard matches any property containing `category` and the keyed maps.
- Worth remembering: a "count then update" stale check is only safe when the UPDATE targets exactly the locked ids. Under READ COMMITTED, row locks don't block inserts.
- Ticket 058: result review round 1, head 8b78481. Verdict: REVISE (posted as COMMENT). The Key-test proof section ships the unfilled placeholders `{p1}`–`{p4}`, so there is no red output for the KEY (both directions), the merge interleaving test or the FK guard. The merge dialog's "rows in left-out groups stay on A" wording is not shown to be asserted.
- Worth remembering: when a report is assembled from a template, check that every evidence block holds real output. A placeholder reads like proof at a glance.
- Ticket 058: result review round 2, head 9252edd. Verdict: ACCEPT — merge (posted as COMMENT). All four key-test mutations now show real red output, restore, green and a clean status. The interleaving red run shows `['lock', 'insert committed', 'update']` and moves 2 rows instead of 1. The "stay on" wording of the merge dialog is asserted in two vitests.
- Worth remembering: when two readers share one value by construction (partners → one household), a key test can only go red "early", for both of them at once. Accept that when the report explains it. Don't ask for a mutation that is impossible.

- Ticket 059: plan review round 1, head 7897bcc. Verdict: REVISE (posted as COMMENT). Open: (1) no rule for syncing the URL `q` into the top-bar box, so the debounced echo can rewrite the text being typed; (2) `--sidebar-width` is set only on `<nav>`, and the plan doesn't say who else reads it (top bar, main, panel padding); (3) no narrow-window rule for 480 px + SidePanel at 1024 px. Q1–Q3 accepted.
- Worth remembering: when an input becomes a view of URL state ("follows `q`"), the plan must say when the URL may overwrite the box. A two-way binding with a debounce and any normalisation eats keystrokes without anyone noticing.
- Ticket 059: plan review round 2, head 844a783. Verdict: ACCEPT PLAN. Review 1's three points are closed: the URL-q sync rule, the readers of `--sidebar-width` (moved to the shell root), and the narrow-window cap `min(stored, max(200, vw − 760))`. Q4 (`MAIN_MIN_WIDTH = 760`) is accepted. Nits: `aria-valuemax` should be the effective maximum, and the drag test should assert on the shell root.
- Worth remembering: a "remembered per device" size needs a rule for the smaller device. Cap what is shown, and never change what is stored.
- Ticket 059: result review, head a56f3b8. Verdict: ACCEPT — merge (posted as COMMENT). The KEY was shown red in vitest and e2e with the filter-row Search put back, then restored. The URL-sync tests show the trailing space kept and back navigation reaching the box. Open note: confirm in the REPORT that the e2e also asserts the nav/top-bar/main edges at 400 px with a SidePanel open.
- Worth remembering: when a REVISE adds an assertion to an existing test, check that the REPORT says the assertion is in the test, not just that the test name passed. A green test name doesn't show which assertions it contains.

- Ticket 060: plan review round 1, head df0d631. Verdict: REVISE (posted as COMMENT). Open: (1) per-profile formats change the `bk:`/`bkref:` ids per person, so two partners uploading the same statement both stage every row (reimport flag is same-uploader only); (2) the re-import test collides with the 041 byte-identical 409; (3) no e2e for "only my formats / no preset"; (4) money-in Link eligibility and learn_link undefined. Q1–Q7 accepted.
- Worth remembering: when a key that goes into a dedupe id (format pk) moves from shared to per-person ownership, the dedupe guard quietly narrows to per person. Check who else could upload the same rows.
- Ticket 060: plan review round 2, head 02555e8. Verdict: ACCEPT PLAN (posted as COMMENT, after 1 REVISE). All four round-1 points are closed: a cross-uploader `possibly_reimported` rule with reference equality for `bkref:`, a re-import test that does not hit the 409, the e2e for "only my formats / no preset", and refund Link targets with the index narrowed to `out` rows.
- Worth remembering: widening a duplicate flag from "same person" to "anyone in the group" adds false positives (partners' real same-size, same-day purchases). That is acceptable only while it stays a flag and not a refusal, and it should be written in Edge cases.
- Ticket 060: result review round 1, head c52f1d9. Verdict: REVISE (posted as COMMENT). The KEY red proof, the test listing, make test/e2e and the screenshots are complete. Open: Revolut through a user format drops `Fee` on every paying row (020 added it), but the report and ADR 019 mention only fee-only lines. A test, the full consequence and an ops check are needed.
- Worth remembering: when a parser is replaced by a generic mapping, list every column the old parser *combined* into the amount. A role the new mapping lacks silently changes money, not just which rows appear.
- Ticket 060: result review round 2, head 5813517. Verdict: ACCEPT — merge (posted as COMMENT, after 1 REVISE). The Revolut fee drop was fixed with a Fee role (Amount + Fee = the debit, as in 020), pinned by a test with companions, recorded in ADR 019 and checked by ops step 5. One optional fix: a stale REPORT line still says "fee-only line skipped as zero".
- Worth remembering: when a review finds silent money drift, a fix that restores the old rule plus a test beats documenting the drift. Afterwards, check that the fee sign on money-in rows is still right (a fee reduces a refund).

- Ticket 061: plan review round 1, head 8ebe367. Verdict: REVISE (posted as COMMENT). Open: (1) a payment spread across files (a per-balance export) is undefined: a second part shares `bkref:` and is silently counted as duplicate, or the merged expense collides with an existing `bkref:` expense; (2) the narrowed link index drops the 040 guard for split parts; (3) the "part 1/2" description would be learned into merchant memory; (4) there is no review-page or vitest evidence for the identical-line problem. Q1–Q4 accepted (Q1 and Q3 with items 4 and 3).
- Worth remembering: when a frozen id leaves out the field that now tells rows apart (currency/amount), check every route where two such rows can meet (across files, not just within one), because ON CONFLICT turns the second row into a silent "duplicate".
- Ticket 061: plan review round 2, head 6197239. Verdict: REVISE (posted as COMMENT). Round-1 points 2, 4 and 5 are closed, and point 1 is closed for uploads made one after the other. Open: (1) staging reads existing rows by key without a lock, so two uploads at the same time (one per balance) still turn the second part into a silent ON CONFLICT "duplicate"; (2) OQ3 still puts "part 1/2" in the suggestion, against §3, and the Undo relearn path is not covered.
- Worth remembering: a "read existing, then decide what to insert" rule added in front of ON CONFLICT needs a lock on the key. Otherwise the race brings back the silent drop the rule was added to prevent.
- Ticket 061: plan review round 3, head 477cf0d. Verdict: ACCEPT PLAN (posted as COMMENT, after 2 REVISE). The cross-file and concurrent paths for a payment spread over several balances are closed: an identity table, a standalone `bkpart:` that keeps `payment_key`, a group-row lock before the identity read with a two-connection serial test, and a part label that is never learned (also on Undo relearn).
- Worth remembering: a frozen id that drops a distinguishing field needs three checks: within a file, across files one after the other, and across files at the same time. Each one turned up its own silent "duplicate" drop.
- Ticket 061: result review round 1, head 703cdd9. Verdict: ACCEPT — merge (posted as COMMENT). The KEY proof is red/restore/green: the first part alone vs the sum of both. The concurrency test is red with the group-row lock removed, because the part is counted `duplicate`. CI `backend`/`frontend` were still running when this was posted.
- Worth remembering: a lock added to serialise "read then insert" can also block unrelated FK inserts (FOR UPDATE takes the KEY SHARE conflict). Pair the lock test with a "this path must not wait" test, which here forced FOR NO KEY UPDATE.

- Ticket 062: plan review round 1, head 7811bea. Verdict: REVISE (posted as COMMENT). (1) The header state is counted over all shown rows, but "Include all" skips flagged/money-in rows, so the header can never show checked. (2) The checkbox node ends up inside the sort button. (3) There are no tests for the active chip, rows beyond page 1, or the Skipped chip. (4) The phone now opens with an Import-all bar by default. Q1–Q3 accepted.
- Worth remembering: a tri-state "select all" that deliberately leaves some rows out has to compute its state over the same rows it acts on. Otherwise it can never reach checked, and clicking mixed flips the meaning.
- Ticket 062: plan review round 2, head c74302d. Verdict: ACCEPT PLAN (posted as COMMENT, after 1 REVISE). All four round-1 points are closed: the header state is computed over the counted set, the checkbox is in `headerCell` outside the sort button, tests for the chip / page two / Skipped chip are named, and the phone behaviour change is stated with "Import N as shown".
- Worth remembering: when a phone flow moves from "decide each card at once" to "tick and import", the default ticks turn one tap into a bulk add. The bar's copy has to name what it adds.
- Ticket 062: result review, head bea671b. Verdict: ACCEPT — merge (posted as COMMENT, after 1 plan REVISE).
- Both KEY mutations were shown red: header removed, and excluded rows sent as skip ("4 skipped"). Then the restore and a clean status. The phone e2e asserts Skipped 0.
- Worth remembering: the phone gained a hand-tick → `add_anyway` path for flagged rows. Desktop tests cover the rule, but there is no phone-specific test. A shared-rule port should carry one test per layout for any path that bypasses a duplicate guard.
- Ticket 063: plan review round 1, head f741997. Verdict: ACCEPT PLAN (posted as COMMENT). Q1–Q4 accepted. To settle in the build: `diff_cents` with more than two people, where the Home colour slot comes from, and the cent shift from the new `kind` cell key.
- Worth remembering: a privacy KEY on "the viewer's Home" also reaches everything computed from Home (budgets, push, search, subscriptions). Make the viewer a required argument at the one shared read (`_links`), so a forgotten caller fails instead of leaking.
- Ticket 063: result review round 1, head 8a281dc (code head 794ae1b). Verdict: REVISE (posted as COMMENT). Both KEYs show real red output, every plan test is mapped, (a)/(b)/(c) are settled, and all 20 screenshots are present. Open: no sha on make test/e2e/KEY, restore and clean status in words only, CI backend/frontend still running, no shown list = figure test for a foreign trip by kind/Paid, and KEY 2's coverage of the new list params is unconfirmed.
- Worth remembering: when a plan changes a grouping key "so that X holds" (here, kind in the Home cell key so a kind-filtered list equals the figure in a foreign trip), the REPORT must show the test of X itself, not only the neighbouring sum identity.
- Ticket 063: result review round 2, head ef0dc32. Verdict: ACCEPT — merge (posted as COMMENT). Every round-1 point is closed: shas on every run, the raw restore and status session for both KEYs, CI 51587562799 success, an 18-case foreign-trip list = figure test, and `kind`/`group` added to the KEY 2 table.
- Worth remembering: asking the REPORT to name the exact parameters a privacy table sends found a real gap (`kind` and `group` were never queried). For a new filter, ask for the parameter list itself, not "the table covers the route".

REVIEW-LOG:
- Ticket 064: plan review round 1, head a78a054. Verdict: REVISE (posted as COMMENT). Open: (1) an always-skip rule matches on `merchant_key` equality, and an empty key would skip every keyless row; (2) staging skips by key while suggestions put an exact-text add rule first, so the two can disagree; (3) the own-name match doesn't name which row field it compares (an IBAN sits in another column); (4) column-skipped lines vs 061 part counting. Q1–Q4 accepted.
- Worth remembering: an "exact match" rule keyed on a normalised value is only as safe as that value's empty case. When normalising can yield "", equality turns into match-all.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 064: plan review round 2, head 9411a28. Verdict: ACCEPT PLAN (posted as COMMENT, after 1 REVISE). All round-1 points are closed: blank keys are refused and never match, one matcher (`applicable_rule`) serves staging and review, own-name fields are named, and column-skipped lines leave before parts are counted. Watch: own names apply only to the uploader's rows.
- Worth remembering: a per-person list (own names) applied to group-wide data has to name *whose* list is read. Otherwise it is wrong for the partner and leaks the list.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 064: result review round 1, head 8950530 (code head c1732ce). Verdict: REVISE (posted as COMMENT, after 1 plan REVISE). Both KEYs were broken and shown red, then restored with a clean status. Every plan test passes in the listing, and all 36 screenshots are present. Open: the build-time "Exact add rule" change leaves Remember overridden by a longer description rule, and the `saved_rule.outranks` warning has no test. CI backend/frontend were still running.
- Worth remembering: when a plan change keeps a case where a user's explicit choice does not take effect, and the only safeguard is a warning, the warning is the feature. Ask for a test of it with a companion.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 064: result review round 2, head be03a4d. Verdict: ACCEPT — merge (posted as COMMENT, after 1 plan REVISE and 1 result REVISE). The `outranks` pytest pair, the wording vitest and a row test per layout were added, and the first was shown red with `outranks` forced false. CI run 51597966539 passed (backend and frontend). The phone tests for money-in and the New value badge were added.
- Worth remembering: a plan change that keeps a case where the user's choice does not take effect is fine only when a test proves both the warning and the behaviour behind it. Here the pytest checks that the next row still uses the longer rule.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 065: plan review round 1, head 82ceb3b. Verdict: REVISE (posted as COMMENT). Q1–Q5 accepted. Open: (1) grew/shrank come from `insights.differences` (the whole previous year, no completeness check), so they ignore the plan's no-comparison rule and its same-days range for the running year; (2) Top shops in a non-main group is undefined (`top_merchants` serves the main group only); (3) KEY 1 has to name the Insights counterpart of each derived figure (`trips_total_cents` is a new sum); (4) how `page.pdf()` reaches the print view mounted only around `window.print`.
- Worth remembering: a rule like "no figure of the year before when the comparison is refused" has to be checked against every section that reads the year before, not only the headline total. Here a second reader (`differences`) carried its own range.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 065: plan review round 2, head c666030. Verdict: ACCEPT PLAN (posted as COMMENT, after 1 REVISE). Grew/shrank now share the compare range and are dropped with `no_compare`. Group scope for shops and recurring is defined. There is a figure → Insights counterpart table, with literal pins where no counterpart exists. The PDF leg stubs `window.print` and asserts section titles first.
- Worth remembering: an "equals Insights" KEY must list which figures have no Insights counterpart. Naming them and pinning them with literal cents is what keeps a derived sum from becoming a silent second calculation.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 065: result review round 1, head d05038b. Verdict: REVISE (posted as COMMENT, after 1 plan REVISE). Both KEYs were shown red, and every plan test passes. Timing is about 920 ms for Home and 430 ms for a group, against a 2 s limit, and CI 51668907023 passed. Open: (1) no command lines and no clean status after the restore; (2) the 29 Feb running-year case was tested only on the date helper; (3) the parameters the Home privacy table sends to `home/analytics/year/` are not listed; (4) optional: a person's percentage parts do not add up to the total shown (50% vs 50% + 1%).
- Worth remembering: when the REPORT says a plan-named edge case "checks the helper", ask for the test at the service or API boundary. A helper test does not prove the endpoint calls the helper.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
065 Year in review — result round 2 — ACCEPT — merge (head 7d4ecfa; plan accepted round 2, result REVISE once).
Remember: a privacy table only proves what it actually queries and hides. Round 1 found the year route asked without the past year or the viewer, against a secret group of a kind the Trips section filters out. Ask for the parameters the table sends and the kind of its fixture group, not only for its completeness test.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 066: plan review round 1, head 4b3cd55. Verdict: REVISE (posted as COMMENT). Q1–Q5 accepted. Open: (1) the "one price" 3 % band is measured against the price's lowest amount, so a foreign price booked only in EUR drifts out of it and would report price changes the ticket forbids; (2) refusals for `from_suggestion`/`from_tracked` are unnamed (weekly, both keys, foreign id, already a rule); (3) no timing limit for a finder run over the whole history on every read; (4) the dismiss test wording is ambiguous; (5) minor: which Insights scope the e2e total compares with.
- Worth remembering: a tolerance written as "highest ≤ lowest + x %" over a whole series is a global band, not a neighbour rule. Slow drift (exchange rates) leaves it over time, so ask for a long drifting series as a test, not only a two-point one.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 066: plan review round 2, head 7079f28. Verdict: REVISE (posted as COMMENT). Round-1 items 1–5 are fixed: the neighbour 3 %, the refusals table, the cost limits, the dismiss tests and the e2e scope.
- Open: the new, unrequested "typed rule covers within 1.5×" can hide a second, real subscription in the same shop (two Apple subscriptions), which breaks "once each". It needs a distinguishing condition (such as the day) and a not-covered test.
- Worth remembering: when an author widens a matching tolerance to fix double counting, ask for the opposite test too. A wider match turns double counting into zero counting.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 066: plan review round 3, head 7550f71. Verdict: ACCEPT PLAN (posted as COMMENT).
- A typed rule covers a tracked item only when key, frequency, day (± 4 monthly / ± 10 yearly) and amount (≤ 1.5×) all match. There is a covered/not-covered test pair. The "different payment" action was declined with a reason.
- Worth remembering: to tell "same subscription, new price" from "second subscription in the same shop", match on the billing day, not on a wider amount tolerance. Watch day clamping (31st) at the edges.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 066: result review round 1, head 8e27aca. Verdict: REVISE (posted as COMMENT, after 2 plan REVISEs). Every plan test passes, the three KEYs were shown red (KEY 1 was strengthened after it failed to bite at first), the 31st/short-month case is tested, the bank warning shows in both places, and the guard tables cover the new routes. Open: (1) the 500 ms limit for a group of 5,000 expenses was not timed over HTTP, and the pure finder alone takes 0.4 s; (2) the KEY restore and clean status are prose; (3) the sha of `make test` and the CI run id are missing.
- Worth remembering: when the seed spreads N rows over several groups, a per-group limit "at N" is never measured. Check that the timing fixture matches the limit's wording, not only the seed's total.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 066: result review round 2, head 90ab498. Verdict: ACCEPT — merge (posted as COMMENT).
- Closed in round 2: the HTTP timing on one group of 5,000 expenses (88 ms against 500, page 459 ms against 2,000), the KEY restores with literal empty porcelain, and green CI 51681980411 on the head. Only e2e and docs files changed after `make test`.
- Worth remembering: a worst-case figure for a pure function (5,000 payments of one shop) can look alarming. Ask whether real data can take that shape before asking for a fallback. Here the per-shop grouping made it far cheaper, and the HTTP run on one group proved it.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 067: plan review round 1, head 4d35b25. Verdict: REVISE (posted as COMMENT). Open: the leaked-link member who can't be removed goes against the ticket's "not left" rule (#105, for Kamran); a replaceable `share_token` breaks the FACTS natural key; the KEY tests already exist, so 067 needs KEYs that bite on its own change; login-row retention and an HMAC; reset parity; memory figures and a chunked-body test for file limits.
- Worth remembering: in a security sweep, a "replaceable" or "rotatable" identifier can silently be a natural key somewhere. Check FACTS before accepting a rotation.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 067: plan review round 2, head b3589ad. Verdict: REVISE (posted as COMMENT). Round 1 is closed, and §8 follows #105 option C. Open: no way back after a wrong or hostile End access (an earlier stranger can end a partner, and a rejoin hits `name_taken`); recurring rules and `claim_state` for an ended name.
- Worth remembering: "joined earlier" is not the same as "trusted". A removal without undo needs its abuse case and a stated way back before it ships.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 067: plan review round 3, head 4880324. Verdict: ACCEPT PLAN (posted as COMMENT). Round 2 is closed: a way back after a hostile End access, rules keep running, and `claim_state` `ended`.
- Worth remembering: a new "ended" state must reach every place that asks "is this person already in the group" (join, claim, adopt), or the way back is closed without anyone noticing.

---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 067: result review round 1, head 3aeae38. Verdict: REVISE (posted as COMMENT). Open: the planned price-change push test for an ended person is missing (a possible data leak, so it can't be "not verified"); three reads are 43–64 % slower after the change, above the report's own one-third noise line, and no reason is given.
- Worth remembering: if a report sets its own noise threshold, check every row of the before/after table against it. A median of 3 is not evidence either way.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 067: result review round 2, head 9a2402f. Verdict: ACCEPT — merge (posted as COMMENT). Round 1 is closed: the price-push test for an ended person is added, the speed is re-measured, and the report is made consistent.
- Worth remembering: to compare before and after, serve both versions together, alternate the requests and show the query counts. Two runs of 3 samples taken minutes apart showed +40–60 % "slowdowns" that were not real.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 068: plan review round 1, head 3f0b2af. Verdict: REVISE (posted as COMMENT). Open: the weekly restore check runs on the live Postgres with no free-disk guard, so a full restore can stop the live app; the ARM fallback must be arm64 under QEMU, not plain x86.
- Worth remembering: a check that runs unattended on the production machine is itself a production risk. Ask what it uses up (disk, locks, connections), not only what it reports.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 068: plan review round 2, head 13e2051. Verdict: ACCEPT PLAN (posted as COMMENT). Round 1 is closed: a free-disk guard (max(2 × live, 3 × dump) + 1 GiB) runs before the restore, the ARM fallback is arm64 under QEMU, and the role is named.
- Worth remembering: a size estimate taken from a compressed dump understates the restore, because indexes and WAL are not in the file. Size the guard on the live database too.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 068: result review round 1, head f41ab6f. Verdict: ACCEPT — merge (posted as COMMENT). The rehearsal ran x86 → real ARM in CI and gave the same OK line and the same balances; the KEY test was shown red; the disk-guard numbers check out arithmetically.
- Worth remembering: when a report prints a guard's refusal with real numbers, recompute the threshold from the formula in the plan. It is the cheapest way to see that the guard uses the input the plan said it would (here the live size, not only the dump).


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 069: plan review round 1, head cabdb02. Verdict: REVISE (posted as COMMENT). Open: `test_a_typed_expense_does_not_change_bank_suggestions` contradicts 030's known-key `learn_from_expense`; the switch from `MerchantMemory` to expenses is not listed as a ticket change; it is not said when the 10 s Undo starts; keyless descriptions have no rule.
- Worth remembering: when a plan says "X does not change", check the CLAUDE.md state line for code that already writes X. A test named for a property the code already breaks either fails or quietly removes the old behaviour.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 069: plan review round 2, head b69d2c0. Verdict: REVISE (posted as COMMENT). Five of six round-1 points are closed. Open: the keyless rule rests on "merchant_key is empty only for blank text", which contradicts 030's digit/legal-form/city stripping and 031's "keyless left out". It needs a cited fallback or a corrected rule, tested with `2026`/`SRL`/`Roma`/prefix-only rows.
- Worth remembering: when a fix to a REVISE answers with a fact about existing code, check that fact against the CLAUDE.md state lines and the plan's own test rows. Here the plan's `Rent 2025`/`Rent 2026` row relied on the very stripping rule the claim denied.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 069: plan review round 3, head e018e01. Verdict: ACCEPT PLAN (posted as COMMENT). The keyless claim is now backed by cited lines (`merchants.py` 63/65) and a run on develop, and blank `text` uses 038's `invalid_parameter`.
- Worth remembering: a REVISE that asks for evidence about existing code is closed by cited lines plus a run's output in the spec, not by restating the claim. Accept the plan once both are there.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 069: result review round 1, head 36cc912. Verdict: REVISE (posted as COMMENT). Open: KEY 1 has no red proof (a control test stands in, and the tap count is not covered at all); CI on the head is "see the checks"; the `balance_drift` race was seen in an unnamed test; the 069 log entries are missing.
- Worth remembering: a control test that passes on the other branch backs an assertion, but it is not the key test going red. When a permission check blocks the red run, send it to Kamran for a local run rather than accepting a substitute.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 069: result review round 2, head ecc8224. Verdict: ACCEPT — merge (posted as COMMENT). KEY 1 has no red run. Kamran accepted it without one in #108, for this ticket only; the control test and the exact 3-tap count stand in.
- Worth remembering: when a permission check blocks the red run, the right route is a needs-operator issue and Kamran's recorded answer. Neither a stand-in test alone nor a workaround is enough. Accept once his decision is quoted in the REPORT and the spec.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 070: plan review round 1, head 0f4a35f. Verdict: REVISE (posted as COMMENT). Three points are open:
  - The `upload_id` retry key has no scope, so a reuse on another group's expense could return that receipt.
  - "10 MB" vs "5 MiB": the limit is not pinned to file or body bytes.
  - "Restoring brings them back" names only the bank revive path.
- Worth remembering: a retry key that answers "200 with the stored thing" is a lookup by a client-chosen id. Check its scope as you would check an address: it needs the same group/expense filter as the read route, and a cross-group test.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 070: plan review round 2, head 3b52a7b. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: "restoring brings it back" was made testable by listing every line that clears `deleted_at` and adding a source guard on it, so a new way back cannot appear unnoticed.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 070: result review round 1, head 491208b. Verdict: ACCEPT — merge (posted as COMMENT). KEY 1+2 red at `f04205b` (8 failed, member companion green), all plan tests listed, CI green. The two-decode memory number is missing; Kamran accepted that in #111 and it is now an ops check.
- Worth remembering: a limit changed during the build (PNG/WebP 50 → 16 MP) was accepted because measured numbers came with it. A promised guard-table row that was dropped must be recorded in the spec's plan changes, not only explained in the PR body.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 071: plan review round 1, head 6bf6385. Verdict: REVISE (posted as COMMENT). Four points:
  - The "old expenses never warn" window starts at the current period, so an import on the last day of a month still pushes on the 1st through the carry chain.
  - Whether a negative carry pushes on day 1 is not decided.
  - KEY 3's red run is a missing feature, not a wrong number.
  - (optional) The merge-preview stale check could reveal a private budget.
- Worth remembering: a "don't notify for backfilled data" rule must not depend on when the job runs. Tie it to the expense's own period (entered after its period ended), and test the run on the day after a period ends.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 071: plan review round 2, head e02ab69. Verdict: ACCEPT PLAN (posted as COMMENT). All four round-1 points are fixed: the alert state now depends on each expense's own month, a carried overspend alone sends no push, KEY 3 goes red from the wrong recursion, and merge staleness never looks at budgets.
- Worth remembering: a "silence on backfill" rule has a price: a late monthly importer may get no warning at all. Write it down as an assumed open question, so the operator can see it and reverse it.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 071: result review round 1, head ffc3158. Verdict: REVISE (posted as COMMENT). Open points:
  - The spec says a push sent at the lower state uses the warning key; the REPORT says it uses the real state's key. The spec's version can send "over" twice in one period.
  - The red command does not match its output ("6 deselected"), and the restore is not shown.
  - "Owner leaves / back again" and "the same claim key sends nothing" have no named test.
- Worth remembering: when a build-time change splits a notification's text from its claim key, check that the once-per-period promise still holds. Ask for a test that runs the whole sequence to the next day and counts the pushes with that text.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 071: result review round 2, head 53109f3. Verdict: ACCEPT — merge (posted as COMMENT). The "over twice" defect is fixed (an "over" push claims both keys of the period). The key-test proof was re-run on the committed files, with the restore and file hashes. Missing plan lines now have tests or are recorded as a plan change.
- Worth remembering: a red-run output whose counts don't match its command ("6 deselected" with no `-k`) means the proof was run on a different tree. Ask for a re-run on committed files, with blob hashes, instead of accepting the explanation.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 072: plan review round 1, head 25371d8. Verdict: REVISE (posted as COMMENT). Two points are open:
  - The XLSX "decimal text yet real numbers" has no stated mechanism. openpyxl types a cell from the Python value, so it is a float/Decimal or a text cell. The test must check the raw `<v>` digits.
  - The CSV "paid − share = balance" claim and production check 3 rely on per-person paid figures, but the file holds only the text "Paid by".
- Worth remembering: when a file format must show money as numbers, ask how the library types the cell. "Integer arithmetic only" and "a numeric cell" conflict unless the writer emits the XML digits itself.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 072: plan review round 2, head fdfeec8. Verdict: ACCEPT PLAN (posted as COMMENT).
- Number cells: integer-made text plus openpyxl's public `data_type = "n"`, guarded by a test that reads the raw sheet XML. "Paid: <name>" columns make paid − share summable with several payers.
- Worth remembering: a claim such as "per person X − Y = balance" needs the per-person X as its own column in the file. A combined text cell like "Ann 30 + Bea 20" cannot be summed.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 072: result review, head a78681c. Verdict: ACCEPT — merge (posted as COMMENT).
- Evidence: KEY 1 failed on real history (`c99acd8`, 50 vs 63 rows). KEY 2/3 were tested with four planted mistakes, 9 failed and then 9 passed after restore. A float-cell plant fails the exact-digits XML test. The row limit dropped from 50,000 to 20,000, based on measured memory.
- Worth remembering: an export's cost is memory more than time. Ask for worker memory under concurrent requests, not only the time per file.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 073: plan review round 1, head 4005a54. Verdict: REVISE (posted as COMMENT). Open: Fix into another group has no id rule (409 or a silent copy in the old group); a repeated 5xx/409 `conflict` is retried forever and looks like being offline; the kept shell must be the precached `index.html` of the same build as its chunks; the id logic must live in `services/expenses.py`.
- Worth remembering: for any outbox or retry design, ask how a row that always gets a server error is told apart from one waiting for a connection. "Retry forever" quietly hides a server bug as being offline.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 073: plan review round 2, head 2468de9. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: an offline shell must be the precached `index.html` of the same build as its chunks, never a runtime copy. Prove it with a build check against the precache manifest, not with an e2e test alone.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 073: result review round 1, head f8c7e2a. Verdict: REVISE (posted as COMMENT). The key-test proofs are complete: KEY 2 fails with 7 rows instead of 1 because Chromium repeats the POST, and the race and build check are shown failing. Two points are open:
  - The vitest titles say "only me"/"exact"/"percent" splits are held back when somebody joins, against §4.4, and the planned e2e companion "Only me is sent" is missing.
  - "403 = undecided" needs the list of 403s the expense POST can give.
- Worth remembering: read the test listing's titles against the plan's rules. A parametrised title that states one outcome for every case hides which cases are refusals and which are successes.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 073: result review round 2, head 380e8f9. Verdict: ACCEPT — merge (posted as COMMENT). The test titles now say "held back" or "sent". There is a browser companion for "Only me is sent". The only 403 of the two routes is `csrf_failed` (all the others are 404), and the client now retries only that one.
- Worth remembering: when "retry on status X" is proposed, ask for the list of every way a route can return X. Narrowing the retry to the one known cause is safer than treating the status code as undecided.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 073: result review round 3, head 448ab4f. Verdict: ACCEPT — merge (posted as COMMENT). After the accept, CI `frontend` went red because a fake server had no answer for `GET /groups/9/`. The fix is test-only: it adds that answer and a wait. It was shown red without the answer and green with it.
- Worth remembering: vitest "errors outside a test" fail CI even when every test passes. A fake server that falls through to a default answer hides timing-dependent crashes, so every route a test navigates to needs its own answer.

---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 078: plan review round 1, head dc6bb47. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: under READ COMMITTED, every statement sees the newest committed state. Sums that must agree belong in one statement (UNION ALL), or in a REPEATABLE READ transaction set before the first read. A race test must assert that its write really landed between two statements, or it passes without testing anything.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 078: result review, head acb855c. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: commit the race tests red before the fix and have the helper prove that the write landed (another backend_pid, the answer changed). Then a green run is real evidence, not a test that passes because nothing happened between the statements.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 077: plan review round 1, head 1386ba8. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: raising Testing Library's wait also needs vitest's per-test limit kept above it. Otherwise the failure says only "Test timed out" and does not name the element. Fake-timer tests of `waitFor` under vitest must show that fake time really advanced.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 077: result review, head 9058fbb. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: under vitest, Testing Library takes its real-timer path, so `vi.useFakeTimers()` drives a `waitFor` only on the failing path. A wait that succeeds then hangs on a trailing `setTimeout(0)`. Use real time for "is found" tests and fake time only for "times out at N s" tests.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 076: plan review round 1, head 335a88c. Verdict: REVISE (posted as COMMENT).
- Worth remembering: when a plan changes who a new split may name, check every stored split that a "new expense" path reads, not only the defaults: category defaults, shop rules, memory and rules. A bulk path that trusts a stored split moves money with no one choosing it.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 076: plan review round 2, head 00c5f51. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a "fallback" split must also drop the row's confidence (`basis`). A rule whose split was replaced but which stays `rule` still feeds bulk, so it imports a split nobody chose.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 076: result review round 1, head 3d4b7fa. Verdict: REVISE (posted as COMMENT). Open: the sharded e2e has 1 unnamed failure and was not rerun on the head; ADR 032 says an undo brings a learned shop's split back, but the report says it does not; the planned `test_query_counts` case is missing; the vitest mapping is incomplete.
- Worth remembering: compare the REPORT's "Known edge" lines with the ADR. A limitation that exists only in the PR body, and that contradicts the ADR, is a decision lost at merge.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 076: result review round 2, head bc887dc. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a limit described as "+N queries" is only a guard if a test pins the exact count. "The existing limits still pass" means the limit is loose, and a loose limit would not catch the next extra query either.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 075: plan review round 1, head 2a5ac26. Verdict: REVISE (posted as COMMENT).
- Worth remembering: a "count is 0" log check needs a positive twin that proves the line exists and is hidden. Otherwise a pattern that also matches an innocent route, or no traffic at all, decides the result. The same goes for a key test aimed at a route that does not exist yet: the red run must come from a named mutation.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 075: plan review round 2, head 0f29db9. Verdict: ACCEPT PLAN.
- Worth remembering: when no log line exists on a healthy server (no access log), the positive twin of a "count is 0" check can be calling the redaction function directly with exact expected output, as long as the test calls that same function.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 075: result review, head 12851b8. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a "same answer for both cases" key test proves privacy only if one red run changes nothing but the SQL list, like 075's (c). Status and body alone would miss a taken branch that reads the owner's row.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 087: plan review round 1, head 22e08ce. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: "saved" in the UI must come after the storage transaction's `complete` event, not after the request to write. A flaky test that passes 40 of 40 is a weak detector. The key test has to hold the bad order open on purpose (writes kept open for 300 ms).


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 087: result review round 1, head 7b27d1b. Verdict: REVISE (posted as COMMENT).
- Worth remembering: when a key test is written first, its red run must still use the FINAL test file. Here the browser spec changed after its red run (a later test's line moved from 111 to 113). Re-run the final test against the old app code in a worktree, and show `git status` clean afterwards.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 087: result review round 2, head 62dfe09. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a re-run of the red test is only convincing when the test file's line numbers in the red output match the green run (here 61/84/113 in both). Check them before accepting a "same file" claim.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 086: plan review round 1, head ce4a779. Verdict: REVISE (posted as COMMENT); Kamran-only points in #132.
- Worth remembering: a guard that adds sentences to refusals is only complete when every deny rule maps to a sentence, and a test fails on a new unmapped rule. A commit status written last-wins must re-check the label and head right before it writes `success`.

---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 086: plan review round 2, head 42f2fe4. Verdict: ACCEPT PLAN (posted as a COMMENT review).
- Worth remembering: a draft PR does not keep the Reviewer routine away. Any `labeled` event with base `develop` fires it, so a trial PR that gets a review label will get a review.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 086: result review round 1, head f6c08a3. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a "minutes at least half" target can be missed for the right reason. When every REVISE round changes code, every round needs a full check. Accept the miss when it is reported per ticket and the cause is the correct rule, not a missing reuse.

---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 079: plan review round 1, head 040d7e6. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: an exit code of 0 from a copy tool proves nothing. `rclone copy` keeps a wrong file with the same size and time, and `rclone check` on crypt compares nothing. A "checked" claim needs a test that damages the remote copy after the copy and still sees a failure.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 079: result review round 1, head b32c504. Verdict: REVISE (posted as COMMENT). Open: KEY 1's red run used a test file that changed afterwards (and Python 3.13); there is no restore or clean-status step; `too_slow` was red only because a name was missing; the expected time was changed from Rome to UTC to match the tests; the image and cron-smoke checks have not run on the head yet.
- Worth remembering: when a test's expected time is "corrected" to the zone the test process runs in, ask which zone the production text uses. A text that follows the process TZ pins the environment, not the rule.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 079: result review round 2, head f73f8e6. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a red run counts only on the final test files. Confirm with a `git diff` between the red-run commit and the head that the test files did not change. A text that shows a time must take its zone from the app's `TIME_ZONE`, and a test must pin it in both zones.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 080: plan review round 1, head ab2fb7b. Verdict: REVISE (posted as COMMENT).
- Worth remembering: when a figure is removed, the plan must list every backend reader with a path (push, exports, year review, fixtures), not only the screens that show it. A budget forecast must say which Home and which base the one-off rule uses.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 080: plan review round 2, head be75d01. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a KEY whose mutation only takes away a signal must use a fixture where losing that signal changes the answer. For example, the waiting row is left out on a payment that would otherwise count as "late". Otherwise the mutation leaves the test green.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 080: result review round 1, head aca5da6. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when the screenshots are stubbed with the plan's worked example, add up the figures on the image: Spent + Known + Everyday must equal the middle of the range. This catches a screen that formats or adds the parts differently from the API, and the stubbed e2e cannot catch it. A table test (plan test 10) listed without parameters hides which rows it covers; ask for the cases when the table matters.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 081: plan review round 1, head 54ab4e3. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: when the server sends one row per date, a "today" can follow the phone's zone and keep working offline. A ticket that converts "amounts" must not shrink silently to converting one figure; a plan that narrows a Scope line must list it as an assumption.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 081: result review round 1, head baab032. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when a planned key-test change breaks the code instead of changing a figure (here a division by zero on the last day), the right fix is a change that makes the figure wrong. Accept it when the plan records the swap. Then confirm with `git diff <red-run commit> <head>` that the test files and the code under test did not change after the red run.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 082: plan review round 1, head 926a2c5. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: when the phone's date decides one view (the card) and the server's day decides another (the groups list), every screen in the same flow must pick one side, here the summary page and Compare. Otherwise a phone east of Rome follows "Trip summary" to "comes tomorrow".


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 082: result review round 1, head f724ae9. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a browser test that fails in a spec whose component this ticket moved is not cleared by "flaky" alone. Ask for the failure rate on develop next to the branch's (here 5/40 against 2/24), and for an issue for the flake. Hidden-mode screenshots are worth reading word by word: the group's title is where a masked name would leak first.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 083: plan review round 1, head 2fa11ce. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: when a ticket says "confirm in its documentation, else leave it out", an address found only in the service's running pages does not count. Revolut and Wise became copy-the-name, and the found addresses are kept in the ADR for later.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 083: result review round 1, head 6da69e8. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when red runs and the head are at different commits, check `git diff --stat <red commit> <head>`. Here only one seed line changed. A KEY "no leak" test is shown red properly only when the planted leak comes from a route other than the obvious one (here group detail, not `pay/`).


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 084: plan review round 1, head 8cbe069. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a KEY whose red change only touches the data-marking migration proves the mark is written, not that it is read. For an exemption KEY, also break the reader (here `limits.py` ignoring `no_limits`) and see every guarded path go red.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 084: result review round 1, head 0f0317a. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: for an exemption KEY, the red run that breaks the reader (`limits.exempt()` → False) is the one that proves it, and it should fail once per guarded path (13 here), not once. For a page of facts drawn from settings, read the screenshot of the "service off" setup: a missing sentence (Cloudflare, the remote backup) proves the facts come from the settings.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 084: result review round 2, head 079c927 (CI timeout only). Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a job cut off by its time limit is not a failed test. Accept raising the limit when the run times show the suite had already grown to it before the ticket, and still require `gate` green with the serial pass finished before merging.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 085: plan review round 1, head 88aaeed. Verdict: REVISE (posted as COMMENT).
- Worth remembering: with schema isolation via `search_path`, ask where the extensions (pg_trgm, unaccent) resolve once `public` is off the path. Also ask whether `on_commit` callbacks run before the path is reset. And for a "404 everywhere" KEY, the red change must fail the 404 rows themselves: a stranger who is in no group already gets 404, so skipping the schema leaves those rows green.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 085: plan review round 2, head e160f44. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a schema copy made with `LIKE … INCLUDING ALL` renames indexes and unique constraints. Anything that tells violations apart by constraint name (038 error mapping, conflict codes) breaks unless the copy restores the original names. Pin it with a name-for-name comparison.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 085: result review round 1, head be19425. Verdict: REVISE (posted as COMMENT).
- Worth remembering: red-run proof needs the command, the change and a clean `git status`. Prose describing the change is not enough. And "I did not trace the last N rows" on a KEY that covers a whole route table means those rows are unproven: name them and show why they stayed green.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 085: result review round 2, head 5828099. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a route-table KEY that runs every row in one shared state lets rows hide each other, both by deleting targets and by changing permissions. Each row should run alone and roll back, so the red count equals "all rows minus the ones listed as expected", with nothing left to explain.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 074: plan review round 1, head 21203a5. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: after a tool upgrade, a claim that some image "never loads" a package must name the path that proves it (here `USE_DOCKER=1 make test` runs vitest in a container). A coverage drop "from counting" must come with the same test and file counts, or it can hide tests that stopped running.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 074: result review, head d3758a9. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when a long suite can't run as one command, shards with identical before/after test-name lists are acceptable evidence. A pinned image tag that no CI job builds (`frontend/Dockerfile`) needs a registry check before merge, or a typo surfaces only on a laptop.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 088: plan review round 1, head 5717f9a. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a "hold while open" counter fails silently when a hold never lets go: the layout just stops following the window. Ask for a count-back-to-0 assertion for each holder, including components that stay mounted while closed. And a flaky e2e that only fails with full-page screenshots can still point to a real bug a person hits (here, a window resized across 1024 px).


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 088: result review, head e519054. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: "tests first, run against develop's build" is a valid red proof with no restore step, as long as each red run names its commit. A cheap mutation run (microtask → immediate read) is the best evidence that a companion test bites. Still ask for the acceptance-spec diff to be pasted, not described.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 090: plan review round 1, head 0e4cbfe. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: a privacy text drafted article by article can still miss one the reader expects, here Art. 13(2)(a), how long data is kept. Ask for a table with one row per Art. 13 point, each pointing to its sentence and its place in the code, including the sections a ticket keeps from before. A promise on the page ("have it corrected") needs a real path, even if it is only an operator command.


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 090: result review, head 9d739f1. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a test can cover 2^n combinations by checking the written lines and then proving once that the page draws exactly those lines. That is valid and fast, but only together with the drawing test. A red result in a full run from a test outside the diff needs a named follow-up (here 085's table-size test, after the database's automatic VACUUM), or it comes back as somebody else's "regression".


---
_Generated by [Claude Code](https://claude.ai/code)_


REVIEW-LOG:
- Ticket 089: plan review round 1, head aa0a776. Verdict: REVISE (posted as COMMENT).
- Worth remembering: a speed plan can measure well and still skip Scope lines it found boring (here, migrations per worker and duplicate cases). Check each Scope line by name. Before a CI job is removed, ask what it did on `main` (does it publish? what still runs there?). A job that is "allowed to fail" needs a visible line in the summary, or it is a silent failure.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 089: plan review round 2, head fa81cd2. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: "looked at, not a cause" passes when it comes with a measured number and a named search area. For a speed ticket that shares fixtures across tests, ask for one planted mistake per converted guard file: isolation alone does not prove the guard still sees its case.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 089: result review, head a175b14. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: when CI reuses a job that passed on the same code (086), anything a later job builds from that job's output, such as coverage on `decide`, may never run on the PR. Before you accept "seen on this PR's run", check whether the jobs it needs were reused. Showing a KEY red by removing its behaviour is valid when the only natural red is an import error.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 089: result review round 2 (code changed after the ACCEPT), head d84a0ec. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a summary script that reads data it can't use (here coverage from another folder → `0 %`) is a silent failure. Ask that "no figure" be printed as a reason, never as a number. A fix for a silent failure should still come with its red line, even when it is not a KEY.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 091: plan review round 1, head 706b346. Verdict: REVISE (posted as COMMENT).
- Worth remembering: a KEY test that fails before the build only because the new fields are ignored has not shown its property. For "a refusal writes nothing", the red must come from removing the transaction or the check. A "message at its field" scope covers every field-level refusal, and each item of a list needs to say which item it is about.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 091: plan review round 2, head 0cbd4f2. Verdict: ACCEPT PLAN (posted as COMMENT).
- Worth remembering: "remove the transaction" is a valid red change only if nothing above the service, such as `ATOMIC_REQUESTS` or a view `atomic`, also rolls back. Otherwise the red never appears. Ask for the red run at the level that really owns the transaction.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 091: result review, head d3f5fdb. Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a marker that means to freeze the date does so only if each test really runs under it. The 044 calendar matrix froze only tests that name `calendar_today`, so the new year broke tests on `develop` unseen. When a date guard appears in a report, ask for one red run that shows it applies.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 092: plan review round 1, head a33b68f. Verdict: ACCEPT PLAN (posted as COMMENT). Operator issue #152: switch on private vulnerability reporting before merge.
- Worth remembering: when test data is replaced by invented data, "same format" is not enough. Each case the tests rely on (parts in two currencies, a fee, odd cents, both balance directions) has to be listed and shown to still be in the new file. Also, red output pasted into a REPORT can quote the old values the ticket removes.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 092: result review round 1, head 55a281d. Verdict: REVISE (posted as COMMENT). Blocker: #152 is still open, because private vulnerability reporting is off. Also: the 058/060 screenshots were not opened, and there is no evidence for Scope 7.
- Worth remembering: an operator step that a public text depends on (SECURITY.md → a report form) blocks the merge until the switch is seen as on. "Its spec used invented files" does not prove that a picture is clean. Only opening the picture does.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 092: result review round 2, head 6741471. Verdict: ACCEPT — merge (posted as COMMENT). #152 closed, private vulnerability reporting checked as on.
- Worth remembering: opening every picture, not trusting the spec, found two real names the spec route would have missed (partner as "invented" person, owner in a help-text example). Date-dependent e2e failures on `develop` (year 2026, 1st-of-month seed) still need their own issue.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 093: plan review round 1, head 77b1846. Verdict: ACCEPT PLAN (posted as COMMENT). All 7 open questions confirmed; `Group.pantry_on` accepted as the one trace in `ledger` (ADR 041 + CLAUDE.md §7).
- Worth remembering: "reuse the old store so a rollback still opens it" is a claim about the OLD code. It needs a list of today's store readers and a test on the unchanged functions, not a test of the new ones. A KEY that removes an idempotency lookup goes red only for kinds that no other unique key already guards.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 093: result review, head feea55f. Verdict: ACCEPT — merge (posted as COMMENT). All four KEYs red by a named change; e2e failures equal to develop's (#153).
- Worth remembering: a rollback claim was proven by listing every reader of the shared IndexedDB store on develop and its `v` filter. One loss remains: an older build's sign-out erases waiting shopping changes. Say a loss like this out loud rather than claim "rollback-safe".


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 094: plan review round 1, head dd4cf22. Verdict: ACCEPT PLAN (posted as COMMENT). All 9 open questions confirmed.
- Worth remembering: when a change kind keeps its old `v` but gains fields, the old app still sends it and uses up its id, so the new part is lost for good after a rollback. Ask for that loss to be written down next to the "new kinds wait unseen" claim.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 094: result review, head 4fa83b7. Verdict: ACCEPT — merge (posted as COMMENT). All five KEYs red by the named change; e2e failures equal to develop (#153).
- Worth remembering: a KEY with two cases can stay green on one case when another part of the setup hides the fault (newly bought pack hid "always have"). Ask for one red change per case, not per test. Also look at the screenshots for dates without a year: a date next December reads as past.

---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 094: result review round 2, head b2e116e (a test-only fix after CI went red). Verdict: ACCEPT — merge (posted as COMMENT).
- Worth remembering: a shared-data test that drops its connection on purpose can poison the next test without a database under `--dist worksteal`. New test files change the order and bring out an older fault, so ask for the pair of tests, in order, red on `develop` as proof.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 095: plan review round 1, head 294e9b6. Verdict: REVISE (posted as COMMENT). There were 4 items: stale `running` AiCall rows hold the 3-at-once slots forever; new hard deletes are not named in FACTS; does `no_limits` reach the AI limits; same-photo sha across the two routes.
- Worth remembering: a "count the running ones" limit needs an expiry for rows whose process died. Otherwise a crash turns a concurrency cap into a permanent outage. Ask for the stale-row test whenever a plan counts in-flight rows.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 095: plan review round 2, head 7526956. Verdict: ACCEPT PLAN (posted as COMMENT). All 5 round-1 items closed in the spec (stale running rows expire at `RUNNING_ENDS` 120 s with their cost kept; deletions named; no AI exemption; same photo = same cleaned bytes; long-receipt check).
- Worth remembering: "same photo on two routes = one call" rests on the stored hash and the upload hash being the same function over the same cleaned bytes. Ask for the cross-route pair through the real client path, not hand-made bytes.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 095: result review, head 533c758. Verdict: ACCEPT — merge (posted as COMMENT). The red-runs file proves KEY 1–7 with diff, red, restore, clean, green. The 3 e2e failures also fail on develop (#153).
- Worth remembering: when a ticket says "link X in the REPORT", check the REPORT itself and not the spec. For money that ran only over a fake wire, the production check that compares with the Console is the real proof of `settle`; ask for the check to be reported after the deploy.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 095: result review round 2, head 11a5bc0. Verdict: ACCEPT — merge (posted as COMMENT). Lazy `import anthropic` plus loggers set again after the load. Red over the old client: 4 failed, including the key in the log after a time-out.
- Worth remembering: a library can raise its own log level when it is imported, after `LOGGING` has run. A "the key is never logged" test has to turn the library's debug switch on before the import, or it proves nothing.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 096: plan review round 1, head d6a2251. Verdict: REVISE (posted as COMMENT). 3 items: food rules typed by a non-consenting member are sent on someone else's consent (needs a sentence at the input); never-use across languages; `max_tokens` 16,000 vs 75 s time-out.
- Worth remembering: group-shared text that is sent to an outside service under one person's consent needs its own notice where it is typed. The asker's consent does not cover what another member wrote, least of all health data.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 096: plan review round 2, head fc3135d. Verdict: ACCEPT PLAN (posted as COMMENT). All 3 round-1 items closed. The legal basis for food rules is #159 (needs-operator), which gates switching an account on, not the build.
- Worth remembering: a production check that measures something unknown (model speed) must give its threshold and its next step. Check 7's "tokens_out / seconds ≥ 80, else lower max_tokens or switch model" is the pattern.


---
_Generated by [Claude Code](https://claude.ai/code)_

REVIEW-LOG:
- Ticket 096: result review, head aed4240. Verdict: ACCEPT — merge (posted as COMMENT). 15 named red changes on cde8877, each with its diff, red output, restore and clean status; all 12 KEY 3 cases are red under at least one of 3a–3e. The 3 e2e failures also fail on develop (#153).
- Worth remembering: when a KEY has many cases and several partial red changes, check the union of the FAILED lines against the case list, not the "N of M" counts per change. Here it was complete. Also: the last full `make test` ran before the guard-table fix, so the `gate` status at head is what proves lint and the full suite.


---
_Generated by [Claude Code](https://claude.ai/code)_
