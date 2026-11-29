# tabloto → sharelo: features worth reusing

Nov 29, 2026 · read-only review of `~/projects/tabloto` (latest landed stage 170, ~2,140 commits, QA-001…QA-195) against sharelo at `develop` 1675716 (ticket 033).

Nothing was changed in either repo. Sources in tabloto: `CLAUDE.md`, `docs/0*-*.md`, `docs/features/F-*.md`, `docs/adr/`, `docs/qa/qa-log.html` + `import-manifest.csv`, `docs/onboarding-log.md`, `docs/09-qa-checklist.md`, the code, and `git log`. Sources in sharelo: `docs/PLAN.md`, `CLAUDE.md`, `tickets/`, `docs/specs/`, and the code paths named below.

**Three facts that frame the whole report:**

1. **tabloto is a condominium-management app.** Its imports are bank/cash statements that become staged rows for review, which maps well onto sharelo's bank import. Most of its other domain (meters, billing runs, dunning, funds) does not apply.
2. **tabloto's "column mapping wizard" does not fingerprint the file format.** A saved `BankStatementMapping` is one-to-one with a *bank account*: the user picks the account at upload, and its mapping is pre-selected. Columns are stored by header text, so reordered or inserted columns still work. A renamed header refuses the upload by name. For sharelo, which has no bank-account entity, a header-set fingerprint is the natural key (see Top 10 #1).
3. **tabloto has no Playwright test runner.** Its browser checks are ~100 plain-Node "walk" scripts that run one after another on purpose against one live server. Its test speed comes from pytest-xdist and a docs-only CI path (see "Testing setup lessons").

---

## 1. Inventory

Effort is for sharelo: S ≤ 1 ticket-day, M = one normal ticket, L = more than one ticket. Paths are relative to `~/projects/tabloto` unless they start with `sharelo:`.

### Imports

| tabloto feature | where it lives | what it does | useful for sharelo? | why | effort | sharelo area it would change |
|---|---|---|---|---|---|---|
| Bank statement column mapping (bank's own CSV/xlsx) | `backend/finance/services_bank_mapping.py`, `finance/models.py` `BankStatementMapping`, `frontend/src/features/finance/BankMappingScreen.tsx`, `docs/features/F-109.md` | User maps file columns to fields once; later uploads to that account reuse it | **yes** | sharelo hard-codes Revolut/Wise headers (`sharelo:backend/importers/banks/common.py` `REQUIRED`); every new bank is a code change. PLAN says "more banks later, on request" | L | `importers/banks/`, new model, `BankImport.tsx` |
| Sniff step (detect kind, encoding, delimiter, header row, guess fields) | `services_bank_mapping.py` `sniff`, `_GUESSES`; `POST /bank-mappings/sniff` | Stores nothing; returns the guesses plus the first 50 lines | **yes** | It makes the mapping wizard a confirmation, not a form to fill | M | `importers/banks/` |
| Live preview of a draft mapping | `POST /bank-mappings/preview`, `BankMappingScreen.tsx` | Parses 10 rows through the draft, errors per cell; Save is enabled only when the preview is clean | **yes** | It stops a wrong mapping from staging a month of garbage | M | frontend mapping page |
| Debit/credit two-column amounts, zero means empty | `services_bank_mapping.py` `_magnitude_text`, `_is_zero` | `0.00` on the unused side is treated as blank; both filled → `amount_invalid` | **yes** (with the mapping) | Most Italian bank exports (Intesa, UniCredit, Fineco) use Dare/Avere columns | S | parser |
| Decimal comma / thousands separator / NBSP | `services_bank_mapping.py`, `parse_signed_amount` | Separator per mapping; exact integer cents, never a float | **yes** | sharelo's `parse_cents` accepts only `[-]digits[.dd]`; an Italian `1.234,56` is refused | S | `importers/banks/common.py` |
| Strict encoding: UTF-8-sig or cp1251, error names the other | `services_bank_mapping.py` `decode` | No silent replacement characters | **maybe** | sharelo already refuses non-UTF-8 (`read_csv`). Add `cp1252`/`latin-1` only once a real Italian export needs it | S | `common.py` |
| File kind read from bytes; `.xls` refused; NUL check | `core/uploads.py` `validate_upload` | Trusts content, not the extension | **yes** | Cheap hardening of `POST bank-imports/` | S | `importers/banks/staging.py` |
| Date format per mapping (`DD.MM.YYYY`, `DD/MM/YYYY`, `YYYY-MM-DD`, `DD.MM.YY` = 20YY) | `services_bank_mapping.py` `parse_date` | An explicit format, so day and month never swap | **yes** | Auto-guessing `03/04` is the classic import bug; tabloto avoids it by design | S | parser |
| Header-name lookup after normalisation (NFC, collapsed spaces, casefold) | `services_bank_mapping.py` | Reordered or inserted columns are harmless; renamed → `mapping_column_missing` | **yes** | sharelo already reads by header name; adding the normalisation makes it tolerate "Completed date" vs "Completed Date" | S | `common.py` |
| Re-upload fingerprint with occurrence index | `finance/services_bank.py` `fingerprint` | SHA-256 over account, date, amount, normalised text, plus the occurrence index of identical rows | **yes** | sharelo's frozen Revolut id (ADR-002) has no occurrence index; two identical coffees at the same second with the same balance are impossible on Revolut, but a generic-mapping bank has no balance column | S | `importers/banks/*` id recipe (new recipe for new sources only; Revolut/Wise stay frozen) |
| `possibly_reimported` flag | `services_bank.py` | A new print with the same (account, date, amount) as a stored row is flagged, never auto-skipped | **yes** | It catches the bank editing a description between exports, which creates a new id | S | `importers/banks/staging.py`, review list |
| Byte-identical file refused (409) | `services_bank.py` (cash branch), F-117 | SHA-256 of the whole file | **maybe** | Cheap UX: "you already uploaded this file on 3 Nov" instead of "0 new" | S | `ImportBatch` (add `file_sha256`) |
| Stateless validate → commit in one transaction | `onboarding/api.py` `validate_bank`/`commit_bank` | Dry run returns the report; commit re-validates inside `atomic()`; an IntegrityError from a parallel upload becomes 409 | **maybe** | sharelo has `dry_run` + `stage_bank_file` already; copy only the 409-on-race mapping | S | `staging.py`, `accounts/api/errors.py` |
| `from_date` drops older rows (`before_start`) | `services_bank.py` | Upload a 3-month export but import from a date | **yes** | Revolut exports overlap months; this also keeps pre-Splitwise-cutover rows out | S | staging + upload form |
| Row cap (`too_many_rows` > 5,000) | `services_bank.py` | Refuses huge files | **maybe** | sharelo has a 2 MB size cap; a row cap is a clearer error | S | `staging.py` |
| xlsx template with a version defined name | `onboarding/bank_xlsx.py` `VERSION_DEFINED_NAME` | A stale template gives one "download a fresh template" error | no | sharelo imports bank exports, not its own templates | — | — |
| Onboarding xlsx (units, owners, meters) | `onboarding/xlsx.py`, `ImportWizardScreen.tsx` | Building setup import | no | Domain-specific | — | — |
| Historical readings / charges / opening state / receivables | `onboarding/readings_xlsx.py`, `billing/services_historical.py`, `finance` `OpeningState` | Condominium history cut-over | no | sharelo's history comes from the Splitwise API (ticket 019) | — | — |
| AI invoice capture (photo → prefilled expense) | `finance/invoice_ai/`, `ExpenseCaptureScreen.tsx`, ADR-020 | OCR/AI prefill of an expense | **maybe** | A receipt photo → amount/shop/date is nice for a 2-person app, but it costs money per call and breaks the €13/year budget | L | new |
| Documents matched to bank rows | `services_bank.py` `_match_documents` (F-119, **uncommitted WIP** in tabloto) | Attach receipts to imported rows | no | Not landed; no receipt storage in sharelo | — | — |

### Review / decision flows

| tabloto feature | where it lives | what it does | useful for sharelo? | why | effort | sharelo area it would change |
|---|---|---|---|---|---|---|
| Phone review: one card at a time, "12 of 140" | `BankMovementsScreen.tsx`, `bank.css` | Each card shows a suggestion sentence and one "Yes, confirm" plus "Skip for now" | **yes** | sharelo shows a long list (`BankImport.tsx`); a month of Revolut is 60–120 rows | M | `pages/BankImport.tsx` |
| Filter chips: To review · Suggested · Done · Skipped · With differences | `BankMovementsScreen.tsx` | Narrows the review list | **yes** | It lets you clear "from rule" rows first | S | `BankImport.tsx`, `GET bank-rows/?state=` |
| Bulk approve with per-row savepoints | `services_bank_plan.approve_planned`, `POST /bank-movements/approve-planned` | Each row is re-resolved under its own lock in its own savepoint; invalid rows are reported with a code, the rest go through | **yes** | "Accept all suggested from shop rules" is the biggest time saver for sharelo's flow; the per-row savepoint is the correct pattern | M | `importers/banks/review.py` (`resolve_many`), new endpoint |
| "Valid" = no flag at all; flagged rows never enter bulk | `services_bank_plan.py` | Bulk never touches a row with a doubt | **yes** | Keeps bulk safe: `possibly_reimported` or no-suggestion rows stay manual | S | same |
| `locked_pending()` = `SELECT … FOR UPDATE`; not pending → 409 | `services_bank.py` | Two reviewers cannot decide the same row | **yes (check)** | sharelo has `_locked` in `review.py`; confirm that a second resolve returns 409 and not a silent second expense | S | `importers/banks/review.py` |
| Suggestions computed on read, never stored | `services_bank.py` `_summary`, `match_unit` | Suggestion follows current rules | already | sharelo `suggest_many` already does this | — | — |
| Possibly recorded: an existing manual entry with the same amount ±3 days | `services_bank.py` `_possibly_recorded` | Flags a bank row that duplicates something typed by hand | **yes** | The household case: partner typed "Esselunga 42.10" on the phone, then the Revolut CSV brings the same row. sharelo has no such check (only `(source, external_id)`) | M | `review.py` (flag), review card "Already added on 12 Nov? Link / Add anyway" |
| Link to hand-entered expense (exact amount) | `services_bank.py` `link_bank_movement` | Marks the bank row as a duplicate of an existing entry | **yes** (with the above) | Resolution for the flag: set `PendingBankRow.expense` to the existing manual expense | S | `review.py`, `PendingBankRow` |
| Ignore needs a reason; only ignored → pending reopens | `ignore_bank_movement`, `reopen_bank_movement` | Audit of skips | no | sharelo's Skip + Undo is lighter and fine for two people | — | — |
| Own-account transfers: skip all / record all | `ignore_own_transfers`, IBAN detection | One tap clears transfers between own accounts | **maybe** | Revolut ↔ Wise top-ups are "money out" rows sharelo stages; sharelo already drops top-ups by Type, but card-to-card transfers between partners still appear | S | `importers/banks/revolut.py` rule or a bulk Skip |
| Income allocation, unit credit, supplier advances, bills, places | `services_bank_expense.py`, `services_credit.py`, `services_advance.py`, `services_place.py` | Accounting decisions | no | Domain-specific; sharelo is money-out only | — | — |
| Confirm restates the act in sentences | `BankMovementsScreen.tsx` | "Record €42.10 Esselunga as Groceries, 50/50" | **maybe** | sharelo shows a result line after the decision (`resultLine`); a bulk confirm should restate the count and total | S | bulk confirm only |
| Meter review / billing run / void / credit notes | `meters/`, `billing/` | Domain | no | — | — | — |

### File/column mapping (cross-cutting)

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Mapping stored by header text, not position | `BankStatementMapping.*_column` | Survives column reorder | **yes** | See Top 10 #1 | — | new model |
| `description_columns` (1–3 columns joined with " · ") | same | Builds a description from several columns | **yes** | Italian exports split "Descrizione" and "Causale"; `merchant_key` (ticket 030) needs the shop text | S | mapping |
| Reference column must be unique in the file | `reference_not_unique` | A repeated reference refuses the file | **yes** | If a bank gives a transaction id, use it as `external_id`; refuse when it repeats instead of silently merging rows | S | mapping parser |
| Header row 1–50 configurable | `header_row` (DB CHECK) | Skips the junk rows above the header | **yes** | Many bank exports start with account info lines | S | mapping |
| Rows without date and amount skipped | `services_bank_mapping.py` | Opening/closing balance and total lines ignored | **yes** | Same reason | S | mapping parser |

### Data validation

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Absent vs blank on partial writes (`UNSET`) + census test over every body-taking route | `core/write.py`, `core/tests/test_write_registry` | A field not sent keeps its value | **yes (check)** | sharelo PATCHes with `partial=True` (`ledger/api/views.py:460,701,977`, `importers/api/views.py:170`); worth one test per route that sends one field and asserts the rest survive | S | `tests/test_api_*` |
| `CellValueError(ValueError)` for every cell coercion | `onboarding/services.py` `_as_int/_as_decimal/_as_date` | One named error carrying the raw text | already | sharelo has `BadRows` with line + column + value | — | — |
| Money as integer minor units | `billing/money.py`, `lib/money.ts` | — | already | sharelo FACTS | — | — |
| Upload content guard (empty → size → type → extension → content) | `core/uploads.py` | Fixed check order | **yes** | See imports | S | `staging.py` |
| Usage-month rule, plausibility checks | `meters/` | Domain | no | — | — | — |
| Refusal codes, each translated | `MovementRefused`, `bankImport.refusals` | Every refusal has a code and UI text | already | sharelo `LedgerError(code)`; add a test that every code the importer can raise has UI text in `lib/bankImport.ts` | S | frontend |

### UI patterns

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Load contract: one loading/failure pattern, `LoadFailureNotice` with `aria-live` | `lib/useLoad.ts`, `lib/loadContract.ts`, `components/LoadFailureNotice.tsx` | "Could not load" is never shown as "nothing here" | **yes** | sharelo uses TanStack Query; 4 pages never mention an error state (`AccountSheet`, `GuestSignOutSheet`, `Login`, `InsightsCategory`). A shared `<QueryState>` component would settle it | S | `components/ui.tsx`, pages |
| Result beside the button; done buttons disabled | `support/ActionOutcome.tsx`, F-63/F-111 | Action feedback where the finger is | **maybe** | sharelo uses toasts/Undo; fine for now | S | — |
| Row expand in place (no request) | `DataTable.tsx` `rowToggle` | Click/Enter/Space expands details | **maybe** | Expense list row details (payers/splits) without opening the sheet | S | `pages/Expenses.tsx` |
| Screen help registry | `components/screenHelp.ts`, `HelpPopover.tsx` | Each screen says what it is for | **maybe** | Useful once sharelo is open-sourced for strangers | S | — |
| ConfirmDialog instead of `window.confirm` | `components/ConfirmDialog.tsx`, QA-022 | Styled, accessible confirm | **check** | grep sharelo for `window.confirm` before release | S | `components/Sheet.tsx` |
| Demo mode (contained demo data, reset command) | `core/demo.py`, `DemoBanner.tsx`, `reset_demo_building` | Try-before-sign-up | **maybe** | Good for the open-source listing (PLAN step 7); `e2e_reset --with-*` already builds most of the data | M | new `seed_demo` command |
| Adaptive layout 390 px / 1024 px | ADR-011, `lib/useViewport.ts` | Desktop layout from 1024 px | **maybe** | sharelo is phone-first; desktop is used for bank review, where a table + drawer beats cards | M | `BankImport.tsx` only |
| Route reachability test (every screen has a way in) | `app/routeReachability.ts`, F-44 | Catches orphan routes | **maybe** | Cheap vitest over the router | S | `frontend/src/lib/router.ts` |
| Landing site (Astro) | `landing/` | Marketing site | no | Not a goal | — | — |
| Dashboards / reports | `HomeScreen.tsx`, `ReportsScreen.tsx` | Domain | no | sharelo has Insights | — | — |

### Settings

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Bank accounts with IBANs (feed own-transfer detection) | `BankAccountsScreen.tsx`, `buildings.BankAccount` | Accounts per building | **maybe** | Only if mapping is per account; a header fingerprint avoids the need | M | — |
| Notification preferences | `NotificationPreferences.tsx` | Per-user opt-ins | already | ticket 033 | — | — |
| Language switch (bg/en) | `lib/i18n.ts`, ADR-010 | i18n | no | CLAUDE.md: English only until a ticket asks | — | — |
| Plans / entitlements | `core/entitlements.py` | Tier gates | no | Not a paid product | — | — |
| Fee types, tariffs, funds, budgets, meters | various | Domain | no | — | — | — |

### Auth / accounts

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Email change confirmed by link | `/email-change[/confirm]`, `EmailChangeScreen.tsx` | Change email safely | **yes** | sharelo has reset + verification (ticket 028) but no email change | S | `accounts/services/`, Settings |
| GDPR export / delete account | `/export`, `/delete-account`, `PrivacyScreen.tsx` | Personal data export and deletion | **yes** (before open-source listing) | sharelo already handles "a deleted profile leaves an unclaimable guest" (ticket 017), so delete is half-designed | M | `accounts/`, Settings |
| Password change (signed in) | `/password-change` | — | **yes (check)** | Confirm sharelo has it; only reset was seen | S | `accounts/api/` |
| CSRF: read cookie per request, refresh after login, retry once on CSRF 403 | `frontend` shared client, `bf010a06` | Fixes the first POST after login returning 403 | **check** | sharelo already reads the cookie per request (`sharelo:frontend/src/api.ts:40`); check the retry-once and the post-login case | S | `api.ts` |
| Throttle keyed on right-most trusted hop | `core/throttle.py`, `e9042ab1` | Spoof-proof client IP | already | sharelo `sharelo/net.py:client_ip` (CF header only when trusted) | — | — |
| Invitations, roles, capabilities, tenant manager | `people/`, `core/managers.py` | Multi-tenant roles | no | sharelo has share links + `GroupScopedView` | — | — |
| Audit log (append-only) | `core/models.py` `AuditLog`, `record_audit` | Who changed what | **maybe** | "Who edited this expense?" is a real question between partners; an `ExpenseHistory` table is smaller | M | `ledger/services/expenses.py` |
| Platform-owner bootstrap command | `create_platform_owner.py` | First account | already | sharelo `create_account` | — | — |

### Admin / ops

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| `/api/health` before host validation, no DB | `core/health.py`, `HealthCheckMiddleware`, `382ac5e8` | A `DisallowedHost` 400 cannot fail the health check and block the deploy carrying the fix | **check** | sharelo's `autodeploy.sh` health step: confirm what URL/host it probes | S | `deploy/autodeploy.sh`, `sharelo/urls.py` |
| Scheduled jobs framework (per-item isolation, log, email on failure, non-zero exit) | `core/jobs.py`, F-92 | One wrapper for every cron job | **maybe** | sharelo has `JobRun` + healthchecks pings; check per-item isolation in `send_notifications` | S | `ledger/services/notifications.py` |
| File retention / orphan sweep | `core/retention.py` | Purges abandoned files | no | sharelo stores no files except staging rows | — | — |
| Backups with password out of argv | `core/backup.py` | `pg_dump` via env | already | `deploy/backup.sh` | — | — |
| Version in the app + release list | `components/AppVersion.tsx`, `docs/deploy/releases.md` | — | already | ticket 024 | — | — |
| Exact-pinned requirements + test | `core/tests/test_requirements_pinned.py`, `09fe6db9` | CI and deploy resolve identical packages | **yes** | sharelo uses ranges (`pytest>=8,<9`) | S | `backend/requirements*.txt`, new test |
| OpenAPI committed + `--check` test | `export_openapi --check`, `test_committed_openapi_is_current` | Schema drift fails CI | **check** | sharelo has `make schema` and `test_api_schema.py`; confirm it compares to the committed file | — | — |
| Multipart wire test (bytes the client sends vs what the route parses) | `frontend/src/api/multipart.wire.test.ts` | Catches form vs JSON mismatches | **maybe** | sharelo has one multipart route (`POST bank-imports/`); e2e `bank.spec.ts` already covers it | S | — |
| Support desk, SLA, QA-board import | `backend/support/*` | Ticketing | no | — | — | — |
| Django admin back office | `*/admin.py` | — | **maybe** | Useful for fixing a stuck row on the server without a shell | S | `ledger/admin.py` |

### Performance

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Query-count pinned in a test (`setup_status` = 14) | `onboarding/services.py` + test | Cost does not grow with data | **yes** | sharelo states "one query each" for analytics (ticket 005) and "one query per foreign sub-group"; pin them with `django_assert_num_queries` on the list endpoints too (`GET expenses/`, `GET bank-rows/`) | S | `tests/` |
| One-pass review context | `services_bank.py` `_Context` | Reads invoices/payments once for the list | already | `suggest_many` | — | — |
| `CONN_MAX_AGE` set inside `DATABASES` | `config/settings/test.py` | `dj_database_url` reads it at import time | **check** | sharelo prod settings: confirm the value actually lands in `DATABASES["default"]` | S | `sharelo/settings.py` |

### Error handling

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| One app-wide handler: domain error → 4xx, IntegrityError → 409 | `backend/api/api.py`, `4c4c37b5` | No 500 for a known refusal or a race | **yes** | sharelo's handler (`accounts/api/errors.py`) maps `LedgerError` and DRF errors only; a stray `IntegrityError`/`ValueError` is a 500 | S | `accounts/api/errors.py` |
| A failed action never looks done | F-63 | — | **yes** | See bug class E2 | S | frontend |
| Positional-only report params | `services_bank._item(sheet,row,column,code,/,**params)` | A param named `column` no longer crashes | no | sharelo's `BadRows` has no kwargs collision | — | — |
| Gate before validation (403 before body parse) | `onboarding/api.py` `_upload_params` | Unauthorised users see 403, not 400 | already | sharelo `registration_closed` is checked before the body (ticket 025) | — | — |

### Accessibility

| tabloto feature | where it lives | what it does | useful? | why | effort | sharelo area |
|---|---|---|---|---|---|---|
| Status in words + icon, never colour alone | `docs/07-design-system.md` | — | already | sharelo budgets (ticket 029) | — | — |
| 48 px tap targets on phone review, no swipe-only actions | F-100 §3.7 | — | already | sharelo uses `min-h-11` | — | — |
| `aria-expanded`/`aria-live` on shared widgets | `DataTable.tsx`, `Toast.tsx` | — | **check** | Confirm the Undo toast is `aria-live="polite"` | S | `components/ui.tsx` |

---

## 2. Top 10 to bring over

Ordered by value for a two-person household expense app.

1. **"Already added by hand?" flag on bank rows, with Link (tabloto `_possibly_recorded` + `link_bank_movement`).**
   This is the most common household double-count: one partner types the expense on the phone, then the Revolut CSV brings the same row.
   - In `importers/banks/review.py:suggest_many`, look for a live `manual` expense in the group with the same `amount_cents` (in group currency), payer = uploader, date within ±3 days, not already linked.
   - The review card says "Looks like *Esselunga · 12 Nov* you added by hand" with **Link** (sets `PendingBankRow.expense` to that expense, creates nothing) and **Add anyway**.
   - Flagged rows never enter bulk accept (#2).

2. **Bulk accept for rows with a confident suggestion (`approve_planned`).**
   - Add `POST bank-rows/resolve-suggested {row_ids | all}` → `review.resolve_many`.
   - Each row runs `resolve_row` in its own savepoint under `select_for_update`.
   - The result lists each refused row with its code; the rest commit.
   - Only rows whose suggestion came from a shop rule or merchant memory, with no flag, qualify.
   - UI: "Accept 34 from your rules (€812.40)", then a confirm restating the count and total. Undo stays per row.

3. **Bank column-mapping wizard for any bank (`services_bank_mapping.py`, `BankMappingScreen.tsx`).** An unknown CSV no longer fails with `unknown_bank_format`; it opens a three-step sheet.
   - **Sniff:** encoding, delimiter, header row, per-field guess from a header vocabulary that includes Italian "Data contabile / Data valuta / Importo / Dare / Avere / Descrizione / Causale".
   - **Map:** one dropdown per field. Amount is either signed, or debit/credit with zero meaning empty. The date format is explicit. Decimal and thousands separators are set per mapping.
   - **Preview:** 10 parsed rows with per-cell errors; Save is enabled only when clean.
   - Stored as `importers.BankFormat(group, name, header_fingerprint, mapping JSON)`.
   - **Recognising later uploads (sharelo needs this; tabloto doesn't do it):** the fingerprint is a SHA-256 of the sorted, normalised header set, so the next upload with the same headers is recognised automatically. Revolut and Wise stay built-in formats with their frozen ids (ADR-002).

4. **A safe id recipe for mapped banks: occurrence index + `possibly_reimported` (`services_bank.fingerprint`).**
   - Mapped sources have no balance column, so the id is `sha256(format_id, date, amount, normalised description, occurrence)`. The occurrence index keeps two identical €1.20 coffees on one day as two rows.
   - If the bank gives a reference column, the reference alone is the id, and a repeated reference refuses the file.
   - A new id with the same (date, amount) as a staged row is flagged `possibly_reimported` and kept out of bulk.
   - Decide the recipe in a new ADR before the first real file, because it freezes once used.

5. **One error handler that never 500s on a known condition (`backend/api/api.py`, QA-130/171/183).**
   - In `accounts/api/errors.py:handler`, map `IntegrityError` → 409 `conflict` (log the constraint name) and `ValueError` from parse helpers → 400.
   - A malformed id in a URL → 404.
   - Add a parametrised test sending blank, garbage and partial values (`month=`, `from=2026`, `merchant=%`) to every route that takes a query parameter.

6. **"Could not load" ≠ "nothing here": one query-state component (`useLoad`/`LoadFailureNotice`, QA-146).**
   - Add `components/ui.tsx:<QueryState query empty=… >` that renders loading, a failure notice with Retry and `aria-live`, the empty state, or the children.
   - Use it on every page that lists data, starting with the four with no error branch (`InsightsCategory`, `Login`, `AccountSheet`, `GuestSignOutSheet`).
   - A guard vitest fails any `useQuery` page that keys an empty state on `length === 0` without checking `isError`.

7. **Partial-update census test (`core/write.py` `UNSET`, QA-081/161).** For each PATCH route, send one field and assert every other stored field is unchanged:
   - `PATCH expenses/{id}`
   - `PATCH recurring/{id}`
   - `PATCH budgets/{id}`
   - `PATCH shop-rules/{id}`
   - `PATCH notifications`

   A registry test fails when a new PATCH view appears without a census entry. Also assert the **API response**, not just the model (QA-084: the screen re-seeds from the response).

8. **Decimal-comma, thousands and Dare/Avere support in the shared parser.**
   - `common.parse_cents` gains a `(decimal, thousands)` spec: NBSP and space thousands, a leading `+`, at most 2 decimals, integer arithmetic only.
   - A `debit_credit()` helper treats `0,00` as empty.
   - The grep test that bans float/Decimal in `importers/banks/` stays.
   - This prepares #3, and it is also what an Italian Intesa/Fineco export needs on day one.

9. **pytest-xdist with per-worker databases + a concurrent-run guard.** See section 4; this is the biggest dev-loop win, roughly 2–2.5× on tabloto's 2,300 tests.

10. **Email change + account export/delete (`/email-change`, `/export`, `/delete-account`).** These are needed before the open-source listing (PLAN step 7).
    - **Email change:** reuse `services/verification.py` signed links, sent to the new address. The change applies on click, and the old address gets a notice.
    - **Delete:** soft-delete the profile and keep members as unclaimable guests (the rule from ticket 017), so balances never change.
    - **Export:** a JSON of the profile's groups, expenses and settlements.

---

## 3. Bug classes to check in sharelo

From tabloto's QA log (`docs/qa/qa-log.html`) and fix commits. "Status" is what a quick read of sharelo showed; **check** means not verified either way.

| # | Bug class | tabloto example | sharelo place to check | status |
|---|---|---|---|---|
| 1 | **Partial update blanks omitted fields** | QA-081: settings PUT with 3 fields blanked `payment_reference_template` (`7755520f`); QA-161 bank account | `ledger/api/views.py:458,699,977`, `importers/api/views.py:168`, and the services they call (`update_expense`, `update_rule`, `update_budget`) | check: `partial=True` is used, but the services must write only the provided keys |
| 2 | **Response omits a stored field → screen "un-saves"** | QA-084: `_settings_payload` hand-built dict missed a key; schema default `[]` served | Hand-built response dicts in `ledger/api/views.py` (balances, summary, analytics) vs serializers; frontend sheets that re-seed from the PATCH response (`ExpenseSheet`, `RuleSheet`) | check |
| 3 | **Domain/parse exception escapes as 500** | QA-130 `as_period("")` ValueError / `"2026"` IndexError → 500 on 5 routes (`7a401ed4`); QA-183/185 malformed id → 500 | `accounts/api/errors.py` (no `IntegrityError`/`ValueError` branch); query-param parsers for `month`, `from`/`to`, `merchant`, `min_amount` | likely: unmapped exceptions fall through to 500 |
| 4 | **IntegrityError on race → 500; validate-then-commit TOCTOU** | `da2dca58` import race → 409 "nothing imported"; `4c4c37b5` budgets IntegrityError → 409 | Two simultaneous `stage_bank_file` (ON CONFLICT DO NOTHING handles rows, check `ImportBatch` counts); `create_budget` vs `budget_exists`; `ShopRule` "one live per text"; `claim_member` | check |
| 5 | **get_or_create through a filtering manager** | `4c4c37b5`: `TenantManager` default `.none()`, so `get_or_create` always created and lost Django's retry | Any `get_or_create`/`update_or_create` on a soft-delete model whose `objects` hides deleted rows (`ActiveBudgetManager`, `LiveMerchantMemoryManager`, `ShopRule`). Today: `BudgetLimit` and `GroupLink` (`ledger/services/budgets.py:90`, `groups.py:39`), which use plain managers | check new code; consider a lint like tabloto's `scripts/check-scoped-upserts.py` |
| 6 | **`get_or_create(defaults=…)` is create-only: seeds never update** | `docs/onboarding-log.md`: four incidents of seed changes not reaching old databases | Category seed migrations, `e2e_reset` defaults, `CategoryDefault` seeding | check |
| 7 | **Derived total not read by every consumer** | QA-091 credit notes ignored by arrears; QA-092 checkout ignored payments | Settlements and twin rows: every reader of "net" must go through `balances.net_balances`. Check `summary.py`, `notifications.py` (Monday summary), `member_summaries` and Insights use the same predicate for `deleted_at` + `personal` | check |
| 8 | **Stored snapshot drifts from live recomputation** | QA-090 `PeriodBill.remainder_amount` written once | `PendingBankRow.split_preset/params` vs the expense after a later edit; `Expense.merchant_key` vs edits (written by `update_expense` – ok); budget `BudgetLimit` history | mostly safe by FACTS; check `PendingBankRow` after the expense is edited |
| 9 | **Missing input silently becomes 0 / equal** | QA-083: a basis summing to 0 → silent equal split; QA-066 skipped meter | `splits.py` with all-zero shares or 0 % on every member; `shared_split_for` when the category default references a member who left; `rates.convert` when the rate is missing (should be `no_rate`, never 1.0) | check |
| 10 | **Batch side effects without per-item isolation** | QA-104 `send_invoices` mail-then-status loop; `5d1cb275` first bad recipient killed mail for all | `send_notifications` (budget alerts + Monday summary loop), `run_daily` generate-due loop, `adopt_guest_members`. Webpush "never raises", but a DB error in one person's claim? | check |
| 11 | **Recorded outcome lies** | QA-142 owner with no email counted as reminded; QA-102 console backend in prod, all recorded as sent | `NotificationSent` claim written before the send succeeds (no device = no claim: ok); password-reset 200 always; `email_send_failed` 502 path; `HTTPS=1` with no Brevo key only *logs* a warning | check |
| 12 | **Field captured once, never re-checked** | QA-140 a revoked person kept getting invoices | Push/email recipients: a profile whose member was removed or whose link is inactive. `PushSubscription` owned by "whoever registered last" (shared device after sign-out → `lib/push.ts:signOut` forgets it; check the server side of a sign-out from another device) | check |
| 13 | **Full-precision / locale number rendering** | `094807d5` 28-digit Decimal overflowed a card; `8d8ca232` "360.000" read as thousands | `lib/money.ts` for every money string; `rate_used` (18,8) shown in the expense sheet; percentages in budgets (`percent_tenths`); `Intl` locale vs the app's English | check |
| 14 | **Unguarded cell coercion; inconsistent "empty"** | `c33d04ec`/`22f56308` bare `Decimal()`/`int()` on cells → 500 | `importers/banks/revolut.py`/`wise.py`: every field read through `BadRows`? Empty `Fee` → 0 is ruled; empty `Amount`? | mostly ok; add a test that bypasses detection and feeds each bad cell |
| 15 | **Bank export: zero on unused side, separators, header guessing** | `52bb370e` ePay `0.00` on both sides | Only relevant with #3 of the Top 10; today `parse_cents` refuses `1.234,56` (safe, but blocks Italian banks) | n/a until mapping |
| 16 | **Re-upload dedupe of genuinely identical rows** | `services_bank.fingerprint` occurrence index | Revolut id includes `balance`, so identical rows differ. Wise uses `TransferWise ID`. A new mapped source needs the occurrence index | ok today; required for new sources |
| 17 | **"Today" in the browser as the UTC date** | `e90e39ab` (QA-190): `toISOString().slice(0,10)` is yesterday 00:00–02:00 local | sharelo has `lib/dates.ts:localToday` and vitest runs in `TZ=Europe/Rome`; grep shows no `toISOString()` in `src/` | ok; add a guard vitest banning `toISOString().slice` in `src/` |
| 18 | **Timestamps formatted in the browser's zone** | `eddc8b22` a 00:00 Sofia reading showed as 31 Oct in Rome | A phone set to another zone abroad (a trip!) showing `created_at`, settlement times, "last run" in `RecurringStatus`; the Settings version date (UTC by design) | check: trips abroad are the normal case for sharelo |
| 19 | **Inclusive date range vs datetime column** | `ff032d02` `[start,end]` DATE vs DateTimeField half-open | Filters on `created_at`/`decided_at` (DateTimeFields) by a `date` range; `ExchangeRate` is date-keyed (ok); budgets month window | check |
| 20 | **Tests depending on the real calendar** | `5c2dc178` demo data hard-coded Mar–Jun 2026, suite red on 2026-07-17; QA-170 two clock reads across midnight | `e2e_reset --with-*` seeds "today" (budgets spec); backend tests that call `timezone.localdate()` twice; recurring `next_occurrence` on the 31st / leap day; Monday summary on a Sunday→Monday boundary | check; tabloto's meta-test seeds at 7 mocked "todays" (Jan 1, end of Feb, 1st, 31-day month end, NYE, leap day) |
| 21 | **Failed fetch shown as empty list** | QA-146: 15 screens `catch { setX([]) }`; QA-131 "No records." on a refusal | Pages without an `isError` branch (`InsightsCategory.tsx`, `Login.tsx`, `AccountSheet.tsx`, `GuestSignOutSheet.tsx`); any `?? []` on `query.data` that then renders "No expenses yet" | likely on at least `InsightsCategory` |
| 22 | **Swallowed submit error; optimistic update without rollback** | QA-159 try/finally with no catch + `void submit()`; `ef65d3e9` logout ignored `response.ok`; QA-052 optimistic toggle without rollback | Optimistic pending expense row (ticket 012) on a 4xx; Undo on settle; Settings toggles (`PATCH notifications`); `lib/push.ts:signOut` when logout fails | check |
| 23 | **Effect dependency re-fetch loop** | `69b8116c` fresh `[]` literal as a hook dependency re-requested on every render | `useEffect` deps in `ExpenseSheet` (rate preview), `FilterSheet`, `ShareSheet` refetch-on-open | check; a test asserting one request per open |
| 24 | **CSRF secret rotates on login** | `bf010a06` token fetched at startup is stale → first POST after login 403 | `api.ts` reads the cookie per request (ok); confirm the first POST after Google sign-in and after `password-reset/confirm` (which signs in) | likely ok; one e2e step would prove it |
| 25 | **Health check behind host validation blocks the fixing deploy** | `382ac5e8` `DisallowedHost` 400 failed the health check | `deploy/autodeploy.sh` health URL and Host header vs `ALLOWED_HOSTS` derived from `SHARELO_HOST` | check |
| 26 | **Email silently off in production** | QA-102 console backend default; QA-105 base URL pointing at the landing site broke reset links | sharelo refuses boot without `EMAIL_FROM` when a key is set, but **no key = console** with only a warning; `origin` from the request host vs `send_test_email --origin` | partly covered; consider refusing boot with `HTTPS=1` and no key, or a loud Settings banner |
| 27 | **Upload validated by extension/size only** | `3149d30d`/`681d40cc` (QA-172) content checks in fixed order | `importers/banks/staging.py:parse_file` (size cap only, then decode) — an `.xlsx` renamed `.csv` gives "not UTF-8" (acceptable); NUL bytes? | low risk |
| 28 | **Two pytest runs share `test_<db>`** | `584750eb` (QA-134) second run drops the first run's DB → false red | Two Claude sessions / cloud + laptop running `make test` on the same Postgres | real risk with the builder routine; see section 4 |
| 29 | **Ranged requirements → CI and deploy differ** | `09fe6db9` (QA-168) 28 of 52 packages resolved differently | `backend/requirements*.txt` uses ranges; the Docker image resolves at build time | likely; pin or add a lock file |
| 30 | **Checks that cannot fail** | `npm --prefix exec tsc` typechecked nothing for 20 stages; `vitest -t "nope"` exits 0; QA-060 walk printed SUCCESS while crashing | `make lint` → `npm run lint` (`tsc --noEmit` — check that it targets the right tsconfig and fails on a planted error); `make test-frontend` exit code; e2e readiness probes | check once with a planted error |
| 31 | **Rate limiter looks like an app timeout in e2e** | QA-094: 22 of 24 walks hit 429 as a bare 20 s timeout | `AuthThrottle` + the email limits (5/hour per address and IP) in e2e specs that register many accounts | check: `REGISTRATION_OPEN` is set for e2e, but the throttle is not |
| 32 | **Phone layout overflow at 390 px** | Most frequent tabloto fix type (`5ca674c4`, `e21cf67c`, …) | Long merchant names, long category paths, large amounts (`€12,345.67`) on cards; `design.spec.ts` | check with a long-text fixture |

---

## 4. Testing setup lessons

What tabloto does that sharelo should copy for speed, in order of payoff. Numbers are tabloto's own (`docs/features/F-80.md`, 8 CPUs, 2,301 tests).

### 4.1 pytest-xdist with per-worker databases (biggest local win)

**Numbers:** serial 667 s → `-n auto` 284 s; CI with `-n 2` cut its Tests step from about 295 s to 247 s.

- **How:** add `pytest-xdist` (exact pin). pytest-django gives each worker its own database automatically (`test_sharelo_gw0`, `_gw1`, …); no custom `django_db_setup` is needed.
- **Defaults:** keep `-n` **out** of `addopts`. Run `-n auto` locally (`make test-backend PYTEST_ARGS="-n auto"` or a `make test-fast`) and `-n 2` (the runner's core count) in CI.
- **Postgres extensions:** sharelo's `ledger 0012` creates `unaccent` + `pg_trgm`. Each worker database runs the migrations, so the test role must be allowed `CREATE EXTENSION`; it already is in CI, so this should just work.
- **Shared state that is not the DB** needs a per-worker path keyed on `PYTEST_XDIST_WORKER`. tabloto's media-root race produced `assert 619 == 618`. In sharelo, check:
  - `E2E_MAIL_DIR`
  - any `tmp_path`-less file writes in `test_deploy_scripts.py`, where throwaway git repos must live under `tmp_path`
  - `push_stub.py`, `hc_stub.py` and `email_stubs.py` if they keep module-level state
  - the LocMem cache, which is per process and therefore fine, and is already cleared by `_clear_throttle_cache`
- **What tabloto's suite already passed under xdist:** about 10 uses of `transaction=True` and its `TransactionTestCase` concurrency tests. sharelo's `claim_member` and savepoint tests should behave the same.

### 4.2 A guard against two test runs on one Postgres

`backend/conftest.py:pytest_sessionstart` in tabloto, with the query in `config/settings/_guards.py:holders_query`:

- Before pytest-django touches anything, it opens a **raw psycopg** connection and counts sessions in `pg_stat_activity` on `test_<db>` or `^test_<db>_gw[0-9]+$`. If any exist, it refuses to start.
- The connection must be raw psycopg because the ORM is blocked at session start. tabloto's first version swallowed that error and always passed.
- Only the controller checks: `if hasattr(session.config, "workerinput"): return`.
- Escape hatch: an env var.
- **Why sharelo needs it:** sharelo's builder and reviewer routines, the cloud session and the laptop can run `make test` against the same Postgres. The losing run sees random reds, and CLAUDE.md rule 6 then makes them look like regressions.

### 4.3 Settings that keep tests fast and deterministic

Already in sharelo:
- MD5 hasher (`settings_test.py`).
- Cache clear (`_clear_throttle_cache`).

Copy from tabloto's `config/settings/test.py`:
- **Every external service pinned to a stub in the test settings, not only in fixtures:** `BREVO_API_KEY=""`, `VAPID_*` unset unless a test sets them, `HC_*_URL=""`, and Google client id. A developer's `.env` can then never switch on a real network call or a slow path.
- **`CONN_MAX_AGE=0` set inside `DATABASES["default"]`,** because `dj_database_url` reads the value at import time. Held connections exhausted Postgres in tabloto and showed up as unrelated 500s.
- **A `stepless_clock` fixture** if WSL clock steps ever cause ordering flakes; tabloto saw backwards steps on WSL2 (QA-167).

### 4.4 CI: skip what a change cannot affect

tabloto's single largest saving: 68 % of CI minutes had been re-testing unchanged code.

- **Docs-only path:** a `detect` job decides whether every changed path is under `docs/` or is `CLAUDE.md`/`README.md`/`VERSION`. If so, the heavy gates are skipped. A marker (`reads_docs`, enforced by an audit hook that fails any test reading docs without it) keeps the tests that *read* docs running.
  - sharelo has several tests that read repo files, such as `test_ops.py` (runbook checks), the token-file byte-identity check, and `test_deploy_scripts.py`. These would need the same marker before a docs-only skip is safe.
  - sharelo's flow commits `docs/specs/NNN.md` in a draft PR first. That plan PR currently pays the full CI price (test + e2e + the 60-minute multi-arch `images` job) for a markdown file.
- **`concurrency: cancel-in-progress`** on every branch except `develop`/`main`. Each push to a ticket branch cancels the previous run.
- **Path-filter the `images` job** (Dockerfile, `deploy/`, `compose*.yml`, requirements, `package*.json`). It is sharelo's slowest job and only matters when those change. tabloto ran everything on purpose and decided against path filters, but sharelo's QEMU arm64 build is a different cost class.
- **Split `test` into parallel `backend` and `frontend` jobs.** Today `make lint` + `make test` run serially in one job.
- tabloto did **not** cache pip/npm (it estimated a 25 s saving). For sharelo, `actions/setup-node` `cache: npm` and `setup-python` `cache: pip` are one line each and also help the `e2e` job. Caching the Playwright browser (`~/.cache/ms-playwright`, keyed on the Playwright version) saves the `--with-deps` download.

### 4.5 vitest

- tabloto's measurements: the default worker count was best (69–78 s), and `--pool=threads` was **slower** (101 s). Do not tune the pool blind.
- It raised `testTimeout` to 15 s because jsdom setup contention caused about 2 timeouts per 8 full runs, and passes `delay: null` to `userEvent` to remove timing flakes.
- `--maxWorkers=2` in CI only.
- **Trap worth a guard:** `vitest run file -t "no match"` exits 0. tabloto's `scripts/run_test.sh` checks that the summary shows at least one test ran. sharelo's agents run single files often, so this is worth having.

### 4.6 Playwright (nothing to copy, but a direction)

tabloto has no parallel e2e; its walks are serial by design ("concurrency is interference" on one database). sharelo's single worker against `sharelo_e2e` with `e2e_reset` is already the more advanced setup.

If e2e time becomes the bottleneck, the sharelo-native next step is new design work, not a port:
- Per-worker databases `sharelo_e2e_<workerIndex>`, created from a migrated **template** (`CREATE DATABASE … TEMPLATE sharelo_e2e_tpl` takes about 1 s).
- One backend server per worker on `8001 + workerIndex`, through a worker-scoped fixture.
- `E2E=1` keeps refusing any name not matching `*_e2e*`.
- `storageState` login reuse per worker.
- Write an ADR first; it changes `docs/e2e.md` and the safety rule on the database name.

### 4.7 Smaller habits worth copying

- **`-q` already in `addopts`, plus `-q` on the CLI, gives `-qq`,** which hides the summary line, so a green run looks like a crash (tabloto QA-109). sharelo has no `-q` in addopts today; keep it that way or document it.
- **A local gate runner that reads the commands from `ci.yml`** (`scripts/run-gates.py`), so "green locally" means the same commands as CI. sharelo's `Makefile` already plays this role; keep CI calling only `make` targets.
- **Prove each check can fail once:** plant a type error and confirm `make lint` goes red; plant a failing vitest and confirm `make test-frontend` exits non-zero. tabloto's `tsc` checked nothing for 20 stages.
- **Pin requirements exactly** and add a test that refuses `>=` ranges (tabloto `core/tests/test_requirements_pinned.py`).