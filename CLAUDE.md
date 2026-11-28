# sharelo — agent operating manual

Project facts only. Process lives in the `spec-driven-development` skill; if this file ever
contradicts it, follow the skill for process and this file for facts, and say so once.

## 1. CONTEXT MAP

Read only what the task needs. If you are opening a fourth unrelated area, stop and re-read
the ticket.

| Task touches | Read |
|---|---|
| Anything | `docs/PLAN.md` (what we're building and why), the ticket in `tickets/` |
| Money, splits, balances | `backend/ledger/services/` and its tests; never views |
| Groups, members, profiles, linking | `backend/accounts/`, `backend/ledger/services/groups.py` |
| Currency | `backend/ledger/services/rates.py` |
| Frontend | `frontend/src/` — pages talk to DRF endpoints only, no business logic in TS |
| Imports (later) | `backend/importers/<source>/` one package per source |

Layout: `backend/` (Django project `sharelo`, apps `ledger`, `accounts`, later `importers`),
`frontend/` (Vite + TypeScript + React, PWA), `docs/` (plan, specs, review log, ADRs),
`tickets/`, `scripts/`.

## 2. FACTS — do not guess these

- **Money is integer cents in every model, service and test.** Never `float`, never `Decimal`
  for amounts. The only Decimal in the codebase is `Expense.rate_used` (18,8). Trap: a
  `/ 100` or `round()` on money anywhere else is a defect, not a convenience.
- **Rounding rule:** floor every share, hand leftover cents one each to members in ascending
  `member_id` order. Lives in `ledger/services/splits.py` and nowhere else. 10.00/3 → 334/333/333.
- **Balances are computed, never stored.** net = paid − owed over non-deleted expenses, ±
  settlements. The sum of all nets in a group is always 0. If a cache ever appears, it is wrong.
- **One currency per group.** `Expense.currency == group.currency` always; the foreign amount
  lives in `original_amount_cents` + `original_currency`, converted at `rate_used`. Rates are
  stored per (date, currency) against EUR; any pair goes through EUR; weekend → previous rate;
  >7 days without a rate → `LedgerError(no_rate)`.
- **split_type enum (exact strings):** `equal`, `personal`, `full_for_other`, `percentage`,
  `exact`, `shares`. `personal` = payer owes 100% to themselves: zero effect on balances, full
  effect on that person's analytics. Analytics "spending" = OWED share, never paid.
- **source enum:** `manual`, `splitwise`, `revolut`, `wise`, `recurring`. `(source, external_id)`
  is unique where external_id is not null; this is the only duplicate guard for imports.
- **Soft delete only** (`deleted_at`). Default manager hides deleted rows; `all_objects` shows
  them. Imports must be re-runnable, so nothing is ever hard-deleted.
- **Categories are two levels** (parent → child), seeded from Splitwise's structure. Max depth 2
  is enforced at the model.
- **Identity:** a `Profile` (Django User 1:1) is one person across all groups. A `Member` is
  that person inside one group, or a guest with `profile = NULL`. A profile appears in a group
  at most once. Guest shares never roll into anyone's Home analytics.
- **Main group + links:** each profile has one `main_group`. Any other group it creates or joins
  gets a `GroupLink(active=True)` automatically. "Move to Home" = two `Settlement` rows (trip
  and main group) pointing at each other via `twin`, in one transaction.
- **Natural keys:** Group → `share_token`; Member → (group, display_name); Expense from an
  import → (source, external_id).
- **Timezone:** expenses carry a `date`, not a datetime; the group's day is the date given.
  Rates are keyed by that same date. The server runs in `Europe/Rome` (`TIME_ZONE`/`TZ`, ticket
  025): "today" is `timezone.localdate()` everywhere, cron times are Rome time; backup names,
  `deploy.log` and the Settings version date stay UTC.
- **Statuses of a ticket:** draft, ready, in-review, blocked, done. Terminal: done.

## 3. HARD RULES — each names the bug it prevents

1. **Postgres only; no SQLite fallback, not even in tests.** Prevents green tests that hide
   constraint and transaction behaviour that only Postgres enforces.
2. **Every multi-row write (expense + payers + splits; the settlement twin pair) is one
   transaction** via the service layer. Prevents half-written expenses that make balances
   wrong with no error.
3. **Payers sum to total, splits sum to total, every member belongs to the group — enforced in
   the service, tested with one failing and one passing case each.** Prevents the silent
   balance drift Splitwise users never notice until settle-up.
4. Never edit a committed migration; add a new one. Prevents divergent schemas between
   laptop and server.
5. Never commit secrets; an empty required env var means "missing" and the app refuses to
   boot. Prevents a wrong-but-booting production.
6. A test that was green and goes red is your regression; fix the code, not the test. Deleting
   or re-aiming a test must name the property that loses its guard.
7. Never commit to `main` or `develop` directly. Branch `claude/<id>-<slug>`, one PR, squash.
8. Business logic in `services/`, never in views, serializers or models' save(). Prevents
   untestable logic and duplicated rules between API and importers.
9. Doc first: a plan in `docs/specs/<id>.md` precedes code; a decision someone will need later
   goes in `docs/adr/` or `docs/REVIEW-LOG.md`, never only in a PR body.
10. **No command that cannot finish on its own**: no `while`/`until`/`for` loops, `sleep`,
    `watch`, `tail -f`, no `&`/`nohup` backgrounding, no foreground dev servers. Wait on CI
    with one `timeout 1800 gh run watch <run-id> --exit-status`. Prevents the hung sessions
    this project's owner has already lost hours to; the settings file denies these too.

## 4. WORKFLOW

Spec-driven-development skill, as practised here:
plan (draft PR) → Reviewer ACCEPT/REVISE → build (ready PR with REPORT) → Reviewer
ACCEPT → merge preflight → squash merge to `develop`. Kamran merges `develop` → `main`.
Ticket key = the `tickets/NNN-*.md` id; it goes in the branch name, PR title and commits.

Definition of Done for a ticket: plan accepted; every test the plan named is in the PR and
green; key test shown red without the fix and restored; `make lint` green; REPORT in the PR
body; `docs/REVIEW-LOG.md` updated with the reviewer's entries; ticket `status: done`.

## 5. COMMANDS

| What | Command | Trap |
|---|---|---|
| Tests (cloud / plain Postgres) | `make test` | Needs `DATABASE_URL`; run `scripts/cloud-setup.sh` first in a fresh cloud session |
| Tests (laptop, Docker) | `USE_DOCKER=1 make test` | `docker compose up` without `-d` never returns; use `make`, which uses `run --rm`; the backend container mounts the whole repo at `/repo` (tests read repo-root files) |
| Backend only / frontend only | `make test-backend` / `make test-frontend` | Both must exit non-zero on failure; CI relies on it |
| Lint | `make lint` | `ruff check` + `ruff format --check` for Python, `tsc --noEmit` for TS |
| Wait for CI | `timeout 1800 gh run watch <run-id> --exit-status` | Take the run id from `gh run list --branch <b>`; no output = no run exists, not "finished" |
| Merge preflight | `gh pr checks <n>`; `gh pr view <n> --json mergeStateStatus` | `UNKNOWN`/`UNSTABLE` = not answered yet; settle on `gh run view <run> --json jobs` |
| Browser e2e | `make e2e` | Playwright starts/stops the servers itself; own `sharelo_e2e` database (`E2E=1` refuses any other name); CI needs `npx playwright install --with-deps chromium` first, the cloud image already has Chromium; see `docs/e2e.md` |
| Rates | `python manage.py fetch_rates --since YYYY-MM-DD` | Network; stub in tests |
| Server deploy | `deploy/update.sh`, `deploy/autodeploy.sh`, `deploy/backup.sh`, `deploy/restore.sh` | Server only (`docs/deploy.md`); always the pair `-f compose.prod.yml -f deploy/compose.server.yml`; tests drive them with stubbed `docker`/`curl` and real throwaway git repos; `make lint` runs `shellcheck` |

## 6. CURRENT STATE

Scaffold exists (ticket 000): Django 5 + DRF project `sharelo` in `backend/` (Postgres only, `DATABASE_URL`), Vite/React/TS skeleton in `frontend/`, `Makefile`, compose, CI. Ticket 001 added apps `accounts` (stub `Profile`) and `ledger` (all core models, constraints, seeded Splitwise categories, `services/expenses.py` create/update/delete with `LedgerError`). Ticket 002 added `services/splits.py` (pure split functions in integer basis points, `split_for_preset`, `default_split_for`), `CategoryDefault`, and `create_expense_from_preset`. Ticket 003 added `services/balances.py` (`net_balances`, `simplify_debts`, `record_settlement`, `member_summary`). Ticket 004 added `ExchangeRate`, `services/rates.py` (ECB parse/fetch, `rate`, `convert`, `resolve_foreign_amount`), `fetch_rates`, and `rate_mismatch` in `create_expense`. Ticket 005 added `services/analytics.py` (owed-share spending by member, category, month, member×category; one query each). Ticket 006 added the real `accounts.Profile` (User 1:1, `main_group`), `GroupLink`, a DB-level one-member-per-profile-per-group constraint, and `services/groups.py` (`create_group`/`join_group_by_token` with `as_main` and one `_auto_link` rule, `set_link_active`, `move_debt_to_home` as a twin settlement pair). Ticket 007 added the full `RecurringRule`, `services/recurring.py` (`create_rule`/`update_rule`/pause/resume/skip/delete, pure `next_occurrence`, `generate_due` idempotent via `external_id="rule:<id>:<date>"`) and the `run_daily` command (rates refresh, then due expenses). Ticket 008 added `services/home.py` (Home analytics: main group plus active-linked sub-groups, converted per (date, member, category) cell so every view agrees to the cent; `linked_trips`, `home_trip_breakdown`) and `rates.rate_resolver`/`range_converter` (bulk rates, one query per foreign sub-group). Ticket 009 added the sign-in API (`accounts/api/`: register, login, logout, Google ID token, `/api/me`), `accounts/services/{auth,google,access}.py` (`member_for`/`require_member` for guest sessions), `Profile.google_sub`, CSRF on anonymous POSTs via `CsrfProtectedAPIView`, a per-IP auth throttle, and the Vite `/api` proxy; see `docs/api.md`. Ticket 010 added the core REST API (`ledger/api/`: groups, join by token, categories and defaults, expenses with presets and PATCH rules, balances, settlements, move-to-home, recurring; every `groups/<id>/` view derives from `GroupScopedView`, the one membership check), OpenAPI via drf-spectacular with the schema committed at `frontend/src/api/schema.json` (`make schema`). Ticket 011 added the web shell (`frontend/`: React Router, TanStack Query, Tailwind 4, `api.ts`, pages for sign-in, groups, join by link and the group shell), `link_active` on `GET groups/` rows, E2E mode (`sharelo/e2e.py`, `e2e_prepare`, `e2e_reset`), the Playwright suite and CI job `e2e`; see `docs/e2e.md`. Ticket 012 added the expense screen (`frontend/src/pages/{Expenses,ExpenseSheet,DefaultSplits}.tsx`, `lib/{money,presets,dates,expenseBody}.ts`: pending row without any share text, Undo on the server id, `detectPreset` read-side only, default split per category in Settings) and two additive API reads: `GET groups/<id>/rate/` (preview, `no_rate`) and `month_totals` on the expense page (`services.expenses.month_totals`); `e2e_reset` also seeds the General `equal` default and the USD rate (see `docs/e2e.md`). Ticket 013 added the Balances page (`frontend/src/pages/{Balances,SettleSheet,MoveToHomeSheet}.tsx`, `lib/balances.ts`, `parseAmountForSubmit`: top card, suggested payments, Settle with Undo, History with the "<trip>: moved to Home" badge) and additive API fields: `transfers[].can_move_to_home` + `to_profile` (rule in `services/groups.py:can_move_to_home`, debtor's own session only), `is_home_side`/`twin_group_name` on settlements, and `DELETE settlements/{sid}/` (soft delete via `Settlement.deleted_at`, twinned rows refused). Ticket 014 added the recurring page (`frontend/src/pages/{Recurring,RuleSheet}.tsx`, `lib/{recurrence,ruleBody}.ts`: `nextOccurrences` mirrors `next_occurrence` inclusively with the day clamp, rule sheet with a three-date preview, Skip/Pause/Resume/Delete, ↻ link from rule-created expenses) and additive backend pieces: `skip_next` refuses a paused rule (`rule_paused`), `recurring_rule` on expense rows, `ledger.JobRun` with `record_job_run`/`job_status` written by `run_daily`, `GET groups/<id>/recurring/status/`, and `e2e_reset --with-recurring-run`. Ticket 015 added the installable PWA (`vite-plugin-pwa`: manifest, icons, service worker with navigations network-only and `offline.html` as the only fallback, nothing under `/api/` cached; `InstallHint`), single-origin serving (`whitenoise` + `sharelo/spa.py:SpaIndexView` catch-all excluding `api`/`admin`/`static`, `FRONTEND_DIST`), cookie flags and HSTS keyed on `HTTPS=1`, and the laptop `compose.prod.yml` (root `Dockerfile`, gunicorn, `cron` on supercronic via `deploy/crontab`); Playwright gained the `served` project; see README "Run it for real on your laptop" and `docs/adr/001-single-origin.md`. Ticket 017 added placeholder members and claim by link: `Member.guest_claimed_at` (set by every claim, profiles too, so a deleted profile leaves an unclaimable guest; migration 0009 marks every existing member claimed), `Member.claim_state` (joined / guest / unclaimed), `services/groups.py` `add_placeholder_member`, `claim_member` (one guarded UPDATE in a savepoint), `release_guest` (called by logout), `adopt_guest_members` (register/login/Google attach the session's guests to the profile, `guest_refused` on `/api/me`); API `POST groups/{id}/members/`, `unclaimed_members` on `GET join/{token}/`, `POST join/{token}/claim`; frontend Add person, "Are you one of these?", guest banner + `AccountSheet`, guest sign-out warning; CI e2e runner pinned to `ubuntu-24.04`. It also changed Home analytics: the main group's own part now counts only members with a profile (`analytics.*(profiles_only=True)`), so existing guests' shares no longer appear in a main group's Home category and month totals, and those figures drop after deploy (correct under FACTS). Ticket 018 added the shareable summary: `GET groups/{id}/summary/` (`services/summary.py:group_summary`, `balances.member_summaries` one-pass, total incl. `personal`, last 10 expenses), Balances "Share" sheet (`ShareSheet.tsx`, `lib/{summaryText,summaryImage,share}.ts`: one `summaryLines` for text and PNG card, refetch on every opening with buttons disabled while fetching, Web Share → clipboard → manual textarea; image share-as-file → download). Ticket 019 added the Splitwise history import: app `importers` (no models), `importers/splitwise/{client,mapper,importer}.py` and `import_splitwise --group --into --map ... [--dry-run]`. It maps every row and collects every error before writing; Europe/Rome dates; foreign rows at the ECB rate rescaled with `split_shares`; one-cent Splitwise gaps go to the lowest member as a signed delta; re-runs skip by `(splitwise, id)` across all groups, and a row held by another group stops the run. Everything is written in one transaction with one `ImportBatch`, followed by a per-currency balance check that is exact on the group currency. `record_settlement` gained `source`/`external_id`/`import_batch`. So far it is tested only against fixtures; README "Import from Splitwise". Ticket 020 added bank CSV staging: `importers/banks/` (Revolut and Wise parsers read by header name, money-out only, text → integer cents; ids frozen in `docs/adr/002-bank-row-ids.md`), `importers.PendingBankRow` (unique `(source, external_id, group)`, the only dedupe guard, inserted with `ON CONFLICT DO NOTHING`), `staging.stage_bank_file`/`dry_run`, the `stage_bank_file [--dry-run]` command and `POST/GET groups/{id}/bank-imports/` (a batch with rows is uploader-only); tested only against fixtures, real exports must be dry-run first. Ticket 021 added the bank review list and shop rules: `importers.ShopRule` (soft delete, one live rule per text per group), `PendingBankRow.expense`/`split_preset`/`split_params`, `importers/banks/review.py` (`suggest_many`: longest rule → last choice for the shop (preset+params from the row) → Uncategorized › General; `shared_split_for` is the one "Shared split per category" rule with a validity guard; `resolve_row`/`undo_row` in one transaction, payer = uploader) and `shop_rules.py`; `ledger.services.expenses.revive_expense_from_preset` (a soft-deleted expense keeps its `(source, external_id)`, so a re-decision after Undo revives it); API `GET bank-rows/` (rows + `category_splits`), `bank-rows/{id}/resolve|undo`, `shop-rules/` CRUD; frontend `pages/{BankImport,ShopRules}.tsx`, `lib/bankImport.ts` (the shown split is the sent split). Ticket 022 added the analytics API (data only): `GET groups/{id}/analytics/` (`by=member|category|month|member_category`, `level`), `GET home/analytics/` (profiles only: guest 401, no main group 404; `trips=lines|spread`; no `member_category` yet) and `GET home/analytics/trip/{group_id}/` (404 when not linked into the caller's Home), all `{currency, from, to, rows: [{key, label, cents}]}` with string keys, built by `services/analytics_report.py` from `analytics.py`/`home.py` only; default range the current month, max 5 years; codes `invalid_date`, `invalid_range`, `range_too_long`, `invalid_by`; see `docs/api.md` "Analytics". Ticket 023 applied the visual design from one token file: `docs/design/tokens.css` (gained `--danger`/`--danger-soft`) is copied byte-identically to `frontend/src/styles/tokens.css`; `styles/theme.css` switches off Tailwind's default palette/fonts/type scale/radii/shadows and maps tokens with `@theme inline reference` (`bg-primary`, `text-owe`, `rounded-card`, `font-heading`, …); self-hosted Inter/Space Grotesk; `make icons` (`frontend/scripts/brand-assets.mjs`) regenerates icons, favicon, `offline.css`, fonts and `brand-stamp.json` and must run after every token or logo edit; manifest/theme-color read the tokens at build; shared UI in `components/{ui,Icon,Logo,Sheet}.tsx`; guard vitests in `frontend/guard/` forbid colour/font literals, default palette classes and `dark:` outside `tokens.css`; Expenses gained the hero balance card (`lib/balances.topCardParts`); e2e `design.spec.ts`, optional `CHROMIUM_PATH` for a non-pinned local Chromium. Ticket 024 added the server deploy pack: `deploy/compose.server.yml` (adds `cloudflared` `tunnel run` with `TUNNEL_TOKEN`, `ports: !reset []` so NO service publishes a host port, `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` derived from `SHARELO_HOST`, `HTTPS` forced to 1), a multi-arch `cron` image (supercronic per `TARGETARCH`, `postgresql-client-17`, `rclone`), `deploy/backup.sh` (03:30 UTC from `cron`, keeps 14, optional `BACKUP_REMOTE`) and `restore.sh` (fresh database only), `update.sh`/`autodeploy.sh` run on the HOST by the systemd timer `sharelo-autodeploy` every 10 min (backup → update → health → rollback; `failed-commit` not retried; exit 2 = rollback failed; `/var/log/sharelo/deploy.log`), `bootstrap.sh`, `deploy/env.server.example`, `version` on `/api/me` shown in Settings (UTC date), CI job `images` (amd64+arm64), `shellcheck` in `make lint`; runbook `docs/deploy.md`, decisions `docs/adr/003-server-deploy.md`. The real server run is Kamran's. Ticket 025 added go-live hardening: `REGISTRATION_OPEN` (env, default false, strict `env_bool`) with the one rule `accounts/services/access.py:can_register` (switch, or the session opened a share link — `GET join/{token}/` records `invite_group_ids` — or holds a guest member); register 403 `registration_closed` checked before the body and 201 on success, Google refuses only new-account creation; `/api/me` `registration_open` + `can_register`, `AuthForm` `canRegister`; `sharelo/net.py:client_ip` (`CF-Connecting-IP` only with `TRUST_CF_HEADER`, forced on by the server compose) for `AuthThrottle`; rollback restores the db when the failed release migrated (`django_migrations` diff via `db`, `predeploy.dump` + `predeploy.sha` marker == release, live db renamed `sharelo_failed_*` never dropped; `docs/adr/004-rollback-restores-db.md` supersedes 003 point 4); healthchecks.io pings (`deploy/hc.sh`, `sharelo/healthchecks.py`; `HC_BACKUP_URL`/`HC_DAILY_URL`/`HC_DEPLOY_URL`, never fail the job) from `backup.sh`, `autodeploy.sh`, `run_daily`; json-file 10m×3 logs on every server service; `TIME_ZONE`/`TZ=Europe/Rome` in compose, `tzdata`, "today" = `timezone.localdate()`; `create_account` command, `deploy/registration.sh open|close`, runbook `docs/ops.md` (with the production checks). Ticket 026 added `check_splitwise --group --into --map [--json]` (`importers/splitwise/check.py:check_group`, read-only: `SET TRANSACTION READ ONLY` and always rolled back): Splitwise vs this group's live `source=splitwise` rows, line by line OK/DIFF for counts (with `only in Splitwise`/`only ours` ids), group-currency balances (exact, cent adjustments allowed, foreign `INFO not compared`), totals per Rome-date year and per category in the original currency; exit 1 on any DIFF. The import and the check share `importer.prepare` and `balance_rows`. `importer.parse_user_map` and `LedgerError.message` were added. Every React Router passes `ROUTER_FUTURE` (`frontend/src/lib/router.ts`), and `setupTests.ts` fails a test that prints a future-flag warning. Runbook: `docs/ops.md` "What a clean check prints" / "What to do with a DIFF". Ticket 027 added Insights: `services/insights.py` (`compare_range` prev/last_year, `projection`/`per_month` integer half-even, `fixed_flexible` = rule-created vs total − fixed, `years` exempt from the 5-year limit, `trips` with inclusive days and per-day) on `category=`/`recurring=` filters threaded through `analytics`/`home` (a `recurring` read converts the rule part of a mixed foreign cell on its own; see `docs/api.md`), analytics API `compare`, `category`, `by=fixed_flexible|year|trip|top_expenses`, `total_cents`/`projection_cents`/`per_month_cents`, trip drill-down `by=category|top_expenses`; frontend 5th tab Insights (`pages/Insights{,Category,Trip}.tsx` under `/g/:id/insights…`, always Home figures, hidden for guests and profiles without a main group), plain HTML/CSS charts in `components/charts.tsx` with "Show as table", `lib/insights.ts`, compare/trips remembered in localStorage; `e2e_reset --with-insights`. Ticket 028 added email via Brevo: `accounts/email/brevo.py` (the only Brevo caller, HTTP API, urllib) behind `BrevoEmailBackend` when `BREVO_API_KEY` is set (`EMAIL_FROM` then required, else boot refuses; no key = console, E2E = file backend into `E2E_MAIL_DIR`; `HTTPS=1` without a key logs one warning), messages in `accounts/services/emails.py` with an explicit `origin` (request host, or `send_test_email --origin`/first `ALLOWED_HOSTS`) and inline `BRAND` colours tied to `tokens.css` by a test; password reset (`services/password_reset.py`, `POST auth/password-reset` always 200, `…/confirm` signs in; Django token, 1 h, single use, a sign-in after the mail also voids it; other sessions end via the session hash), email verification (`Profile.email_verified_at`, `services/verification.py` signed 3-day idempotent links, sent after register and from the Settings banner `VerifyEmailGate`, Google sign-in verifies; migration 0006 marks Google profiles), 5/hour limits per address and per IP in Postgres (`accounts.EmailRequest` with `kind` reset|verify, separate budgets); `/api/me` `email_enabled` + `profile.email_verified`; pages `/forgot`, `/reset/:uid/:token`, `/verify/:token`; runbook `docs/ops.md` "Email (Brevo)" + 028 production checks; `docs/adr/005-email.md`. Ticket 029 added monthly budgets: `ledger.Budget` (main group + category, soft delete, one live budget per category) and `BudgetLimit` (`valid_from` = 1st of the Rome month a change is made, the only stored copy of a limit; migration 0010), `services/budgets.py` (`create_budget`/`update_budget`/`delete_budget` apply from the Rome month made, `budgets_for_month`, `budget_status`: spent = ONE `home_spending_by_category(..., "spread", level=2)` read so it equals the Insights bar with trips spread, level-1 adds children; state in integers: `over` > limit, `warning` ≥ 80 % incl. exactly 100 %; `percent_tenths` floored; 027 projection), API `groups/{id}/budgets/` CRUD + `status/?month=` (main group only: guest 401, other groups 404; codes `invalid_amount`, `budget_exists`, `invalid_category`, `invalid_month`), frontend Budgets card under the Insights hero (month view), category-page bar, Settings → Budgets (`pages/BudgetSettings.tsx`, `lib/budgets.ts`, `components/BudgetBars.tsx`; warning = `--money-owe`, over = `--danger`, always icon + words); e2e `budgets.spec.ts` seeds today and opens the current month; see `docs/api.md` "Budgets". Ticket 030 added merchant memory: `ledger/services/merchants.py` (`merchant_key`: processor prefix, every token with a digit, trailing legal forms/cities/country codes; `learn`/`lookup_many`/`forget`/`learn_from_expense`, the last called by `create_expense` for `source=manual` and only for a known key, description + category only), `ledger.MerchantMemory` (per group, one live row per key, soft delete = Forget; migration 0011), `PendingBankRow.merchant_memory` + `decided_at` (`importers/0003`, set only by `resolve_row`; Undo relearns only from rows linked to that live memory, newest by `decided_at`), backfill `importers/0004` (reverse no-op); bank suggestion order rule (also matched on the key) > memory `history` > `none` (renamed from `default`) with `description`/`times_used`, `resolve` takes `description`; API `GET merchants/[?text=]`, `DELETE merchants/{m}/`, `POST merchants/{m}/make-rule`; frontend editable description + "from history · used N×", new-expense sheet pre-selects a known shop's category, Settings → Learned shops; one-time production check in `docs/ops.md`. Ticket 031 added Insights Subscriptions and Top shops: `services/subscriptions.py` (active rules = live, not paused, `end_date` ≥ Rome today; the rule's YEARLY amount split once with its own split, Home profiles' parts summed, one line per rule even when both partners linked the trip, a foreign line converted once at today's rate; a commitment per year, not the sum of generated expenses), `insights.top_merchants` (main group only, sources manual/revolut/wise, Home share > 0, grouped by `merchant_key`, label = live memory else newest description, keyless left out) and `merchant_expense_ids` (the same predicate behind `GET expenses/?merchant=<key>`, so the list count equals the card's visits); analytics `by=subscriptions` (`per_month_cents` = total / 12 half-even) and `by=top_merchants`; `analytics.top_expenses(sources=)`; frontend cards after Fixed vs flexible (shop taps open the MAIN group's list via `/api/me` `main_group_id`) and the Expenses shop chip; `e2e_reset --with-subscriptions`; production checks in `docs/ops.md`. Roadmap in `docs/PLAN.md` "Build order". Tickets 000–008 cover
step 0 (scaffold) and step 1 (core engine). This section is updated by the Author at each
merge: one line, what now exists.

## 7. STANDING DECISIONS

**Question budget:** ask (via a `needs-operator` issue) only for forks that are irreversible or
change the plan's Key decisions. Take the reversible default, note it in the plan's Open
questions as "assumed", and continue.

- Own app, not a Spliit fork. Python/Django because the owner is a Python developer.
- No Docker daemon in cloud sessions: `scripts/cloud-setup.sh` starts Postgres as a process.
- Hosting, domain, email (Brevo), and sign-in providers (Google OAuth) are release-step work;
  do not scaffold them early. Email/password auth works without any email sending until then.
- Analytics chart design is decided by Kamran before the analytics UI ticket; do not design
  dashboards unasked.
- Pantry/meals module is phase 2 in a separate app; nothing in `ledger` should anticipate it.
- Splitwise category tree is seeded verbatim so the five-year import maps 1:1; rename later
  in the UI, not in the seed.
- ⚠️ Never add a stored balance, cached total, or denormalised "owes" column without reading
  FACTS "Balances are computed" first.

## 8. STYLE MICRO-RULES

- Type hints everywhere; `LedgerError(code=...)` is the only domain exception.
- Tests are named for the property, not the function: `test_splits_sum_to_total`, not
  `test_split_equal`.
- No comments restating code; comments state the reason or the trap.
- Frontend strings in English; no i18n until a ticket asks.

Skills this repo relies on: `spec-driven-development` (process), `proving-tests-bite` (key
test discipline), `working-agreements`, `silent-failure-patterns` (review lens),
`browser-e2e-with-mock-auth` (from the web-app step on).
