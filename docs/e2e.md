# Browser tests (Playwright)

Runs **locally only** (laptop or a builder session), never in GitHub CI (ticket 034, decision
2026-11-29); a UI ticket's REPORT carries the `make e2e` summary line. How the layers fit
together and how to add a test: `docs/testing.md`.

`make e2e` builds the frontend, runs `e2e_prepare --workers $E2E_WORKERS` (which refuses, before
any DROP, while another run holds `sharelo_e2e` or a `sharelo_w<N>_e2e`; ticket 037,
`docs/testing.md` "Concurrent runs") and then `playwright test` in `frontend/`, with `E2E_WORKERS` workers (default: half the CPU cores, at least 1) and
`fullyParallel: true`. Playwright's `webServer` list starts, per worker `N`, Django
(`E2E=1 E2E_WORKER=N manage.py runserver 81NN --noreload`, which also serves `frontend/dist`
for the `served` project) and `vite preview` on `41NN` proxying `/api` to `81NN`
(`E2E_API_PORT`), and stops them afterwards; never start either by hand. `e2e/fixtures.ts`
points `baseURL` at the current worker's servers (`testInfo.parallelIndex`). Change the worker
count only through `E2E_WORKERS`: `--workers` would start workers that have no servers.
`make e2e-one T=<file.spec.ts | title grep>` runs one spec (no rebuild unless `dist` is
missing, `--no-deps`).

In a cloud session, run `CHROMIUM_PATH=/opt/pw-browsers/chromium make e2e`: the image lacks the
headless shell the pinned Playwright looks for (`docs/testing.md` "Troubleshooting").

- **Projects (Chromium only):** `isolation` (runs first and alone: the KEY test that two
  workers on the same fixture do not interfere), `phone` (390×844, touch — every other spec),
  `served` (`pwa.spec.ts` against the worker's Django), `desktop` (`desktop*.spec.ts`, no touch:
  `desktop.spec.ts` the 1280×800 smoke, `desktop-shell.spec.ts` the 052 shell at 1440×900, `desktop-routes.spec.ts` the 055 route sweep).
  Only `desktop` renders the desktop layout (≥ 1024 px, `docs/design/desktop.md`); the other
  projects inherit 390×844. A context a spec opens with `browser.newContext()` without a
  viewport gets Playwright's 1280×720, which is desktop width.
- **Databases:** one per worker, `sharelo_w<N>_e2e` (`sharelo/e2e.py:worker_database_name`;
  the worker goes before the suffix so the `_e2e` guard is unchanged). `e2e_prepare` creates
  and migrates `sharelo_e2e` (needs CREATEDB, else it prints `createdb sharelo_e2e`), then
  with `--workers N` drops and re-creates each worker database as a `TEMPLATE` clone of it,
  after checking every name. `e2e_reset [--worker N]` refuses unless `E2E=1` and the database
  name ends in `_e2e`; the settings refuse to boot in E2E mode on any other name, on a
  foreign `ALLOWED_HOSTS`, or on an `E2E_WORKER` that is not a non-negative integer.
- **Mail:** each worker's backend writes into `frontend/.e2e-mail/w<N>/`; `mail.ts` reads the
  current worker's directory.
- **Reset:** before every test, `e2e_reset --worker <N>` (helper `resetFixture`) truncates the worker's database: all tables except `django_migrations`, `django_content_type`,
  `auth_permission`, `ledger_category` and `ledger_exchangerate`, then seeds the fixture below.
- **Fixture:** `a@example.com` / `password1234` ("Alice") and `b@example.com` ("Bea") share main group "Home"
  (EUR). "Rome trip" (EUR) belongs to Bea only, share token `e2e-rome-token`.
- **Fixture rows added in 012:** Home has one `CategoryDefault` for Uncategorized › General with preset `equal` (General is the category the add sheet preselects in a group with no expenses). `ledger_exchangerate` is not truncated, so the reset upserts USD 1.10 per EUR for today with `update_or_create` on `(date, currency)` and deletes every GBP row (GBP has no rate, which the no-rate test needs). A 100.00 USD expense stores `rate_used` `0.90909091` and `amount_cents` 9091.
- **013 specs (`balances.spec.ts`):** no change to the fixture. Trip tests make Alice join Rome trip through `POST join/<token>/` while logged in as her, then log in as Bea (`loginAs`); debts are seeded with `owes()` (creditor pays, preset `full_for_other`). The guest ("Gus") joins through the invite page in a second browser context.
- **014 specs (`recurring.spec.ts`):** `e2e_reset --with-recurring-run` (helper `resetFixture("--with-recurring-run")`) additionally seeds one rule in Home: "Rent", 95000 cents, monthly on day 1, paid by Alice, equal split, start 2026-01-01, then calls `generate_due(2026-01-15)` and `record_job_run("run_daily", 2026-01-15T07:13Z)` with those fixed literals. That leaves one expense "Rent" 950.00 dated 2026-01-01 and the rule's next date 2026-02-01. The fixture calls the two services the `run_daily` command calls instead of the command itself, because the command fetches ECB rates over the network. Specs that create a rule through the UI use the 1st of next month (computed once in the spec) as start date, never today.
- **027 specs (`insights.spec.ts`):** `e2e_reset --with-insights` additionally seeds, at literal dates, Home spending split 50/50 by Alice and Bea (`INSIGHTS_HOME` in `e2e_reset.py`; the Rent rows carry a "Rent" rule, so they are Fixed) and adds Alice to "Rome trip" with two July 2026 expenses (`INSIGHTS_ROME`). The spec opens `?view=month&period=2026-11`, so its figures never move with the clock: November 2026 = 1,672.80 (Fixed 950.00), October 2026 = 1,606.60, November 2025 = 1,300.00, year 2026 = 4,899.40, Rome trip 1,620.00 over 5 days. Only the "On track" card depends on today (shown while today is in the opened period); the spec does not assert it. Screenshots (light and dark, full page for the month, year, category and trip screens) go to `docs/screenshots/027/`; for full-page shots the spec makes the bottom nav static so it does not cover the page.
- **029 specs (`budgets.spec.ts`):** no change to the fixture. A budget applies from the month it is created in, so the spec cannot use the literal November 2026 of `--with-insights`: it seeds one 312.80 Groceries expense dated today (`seedExpense`, 50/50 Alice and Bea, so our shares are 312.80), creates budgets through Settings and opens the current month. Limits 400.00 → `ok` 78.2 %, 390.00 → `warning` 80.2 % "almost used", 289.70 → `over` "over by 23.10"; a "Food and drink (all)" budget of 300.00 shows on the category page as over by 12.80. Screenshots (light and dark) under `docs/screenshots/029/`. Not covered: past months' limit history and the Rome-month boundary in the browser (backend tests pin both), a trip expense in the browser.
- **031 specs (`subscriptions.spec.ts`):** `e2e_reset --with-subscriptions` adds the flatmate placeholder Flo to Home and four rules 50/50 Alice/Flo (Rent 950.00 monthly, Netflix 17.99 monthly, Insurance 240.00 yearly, and Gym 40.00 monthly **paused**), so the Subscriptions card shows 5,927.94 / year · 494.00 / month with three rows; and three shop expenses dated today (Rome) 50/50 Alice/Bea — "ESSELUNGA SPA 4417" (revolut), "Esselunga 0921" (wise), "Bar Mario" (manual) — plus a learned shop "Esselunga", so Top shops shows Esselunga 2 visits 100.00 and Bar Mario 15.00 in the current month (the page's default). The `--with-insights` seed is untouched. Screenshots (light and dark) under `docs/screenshots/031/`. Not covered in the browser: a linked foreign trip's rule, an ended rule, Year view (vitest and backend tests cover them).
- **066 specs (`found-payments.spec.ts`, `desktop-found-payments.spec.ts`, shared `foundPayments.ts`):** `e2e_reset --with-found-payments` seeds payments that end a few days before today: five suggestions (Cleaner weekly, Gym from a bank file, Insurance yearly, Hosting in USD, Netflix), two tracked (Spotify with a price change, Magazine stopped) and weekly Esselunga receipts that must not be suggested. The yearly total is compared with Insights in **Home scope**, where Alice and Bea both count and no linked group adds anything. `--tracked-payments N` tracks N more; the speed tests use it with `--many-expenses 5000` (Home and trips) and `10000`, which puts 5,000 in Home alone (2 s a page, 500 ms for `GET subscriptions/`, three runs each, printed). Screenshots in `docs/screenshots/066/`.
- **065 specs (`year-review.spec.ts`, `desktop-year-review.spec.ts`, shared `yearReview.ts`):** `e2e_reset --with-year-review` seeds literal rows for 2023 (from 14 March), 2024 and 2025, two trips and a linked garage that is not a trip; only the running year moves with the clock (1 January and today). `--many-expenses N` adds N bulk rows over Home and 8 linked trips (JPY and SEK among them); the speed test loads 5,000 in under 2 s. KEY `test_hidden_amounts_leave_no_amount_in_the_image_or_the_pdf` records `fillText`, stubs `window.print` so the print view stays mounted, reads the real `page.pdf()` with **`pdftotext`** (package `poppler-utils`; without it the test fails, never skips) and first asserts every section title is there. Screenshots in `docs/screenshots/065/`.
- **063 specs (`insights-people.spec.ts`, `desktop-insights-people.spec.ts`, shared `people.ts`):** `e2e_reset --with-people` seeds November 2026 (and one October row) with an uneven half, a 25/75 split, a personal and a full-for-the-other expense in Home, and the trip "Lisbon" with Tim, who has no account. November in Home: Alice 113.35 spent / 165.01 paid, Bea 168.33 spent / 60.00 paid; Lisbon 33.34 / 33.33 / 33.33. The specs click a number and read the same amount in the list. Screenshots under `docs/screenshots/063/`. Not covered in the browser: a foreign trip, a partner's private group, more than eight people (backend tests and vitest cover them).
- **054 specs (`desktop-insights.spec.ts`, `desktop` project at 1440×900):** `e2e_reset --with-insights` as for 027; its rule-created "Rent" rows now also carry `source="recurring"` (as `generate_due` writes them), so the Fixed panel's `source=recurring` list sums to Fixed 950.00. November 2026: total 1,672.80, Food and drink 486.40 (panel footer 486.40), year 2026 4,899.40, Rome trip (group scope) July 2026 with 324.00 a day. The KEY `test_desktop_numbers_equal_phone_numbers` seeds one expense today, opens Insights without a period at 1440×900, then resizes to 390×844 and compares the period label and total; then compares every Where-it-went bar at November 2026. Screenshots light and dark under `docs/screenshots/054/` (HomeMonth, HomeYear, TripByDay, DrillDown, Empty). Not covered in the browser: the range view and its invalid-URL notice, a foreign trip panel, budget rows (vitest covers them).
- **055 specs (`desktop` project at 1440×900, plain `e2e_reset`):** `desktop-routes.spec.ts` (KEY) opens every entry of `frontend/src/desktop/routeList.ts:DESKTOP_ROUTES` — the public routes signed out (`/reset/x/y`, `/verify/x`, `/confirm-email/x` are invalid-link pages on purpose), the rest as Alice; Home is group 1, the Rome trip token `e2e-rome-token`, the drill-down samples use category 1 and trip 2 (the redirect is checked by its URL only) — and writes `docs/screenshots/055/<shot>-{light,dark}.png`. `desktop-screens.spec.ts`: a Groceries budget of 400.00 edited inline to 450.00 (reload, `budgets/status` `limit_cents` 45000) and refused for "lots"; members + Add person "Pia"; the groups overview with one 50.00 half expense (Alice "you are owed 25.00") and a new group "Lisbon"; search "pizza" over "Pizza night" + "Rent"; `/login` centred. A new route in `App.tsx` must be added to `DESKTOP_ROUTES` (vitest `routeList.test.ts` fails otherwise).
- **032 specs (`search.spec.ts`):** `e2e_reset --with-search` adds to Home, 50/50 Alice/Bea: "ESSELUNGA SPA 4417" revolut 2024-12-31 (25.00), "esselunga milano" wise 2025-01-01 (18.00), "ESSELUNGA SPA 4417" revolut 2025-03-04 (60.00), "Esselunga 0921" manual 2025-11-20 (40.00), "Café Rossi" 3.50 and "Farmacia Centrale" 12.00. Searching "esselunga" shows 4 rows and "4 expenses · 143.00 · our share 143.00 EUR"; 2025 in the Filters sheet narrows it to 3 rows · 118.00; removing the date chip restores 4; `?q=cafe` finds "Café Rossi". A calendar year that is also a preset is named by the preset ("Last year" while it is 2026). The 031 spec now finds the shop chip as `chip-merchant`. Screenshots (light and dark) under `docs/screenshots/032/`. Not covered in the browser: the Home-wide list ("Include linked trips"), the amount and payer fields, the Insights category links (vitest and backend tests cover them).
- **072 specs (`exports.spec.ts`, `desktop-exports.spec.ts` at 1440×900, shared `exports.ts`):** `e2e_reset --with-export` adds 130 expenses to Home from 1 March 2026 (63 "Market", all with different amounts, among them one paid by two, one in USD and one named "=SUM(A1) …"), a payment and the linked GBP trip London. KEY `test_the_file_holds_exactly_the_filtered_list` loads every page of the list, exports it through the real buttons and compares each row, the count and the total, for the group and with linked trips. The saved file is read by `e2e/read_export.py` with the backend's openpyxl. Compare and Year in review are compared with the page too; a refused export stays on the page. Screenshots light/dark under `docs/screenshots/072/`. Not covered in the browser: the phone's real share sheet and a real Excel (`docs/ops.md`).
- **071 specs (`budgets-071.spec.ts`, both widths in one spec):** `e2e_reset --with-budgets` adds 350.00 of Groceries last month and a whole-group Groceries budget of 400.00 that carries over since then, so this month has 450.00 whatever today is. The spec adds 312.80 Groceries and 100.00 Dining out today (half each) and two personal budgets of Alice: 150.00 a month (156.40, over by 6.40) and 600.00 a year. `test_phone_and_desktop_show_the_same_budgets` compares the rows' texts. `budgets.spec.ts` (029) is unchanged.
- **070 specs (`receipts.spec.ts`, `desktop-receipts.spec.ts` at 1440×900):** `receipt-sideways.jpg` has four coloured quarters, is stored turned with direction 6 and holds a GPS block; the specs read the corner colours from the pixels on screen. An upload held back and then broken, Retry, drop and paste as real events, the address after signing out. Files land in `backend/.receipts` (not in git) under random names, so the workers do not meet. Screenshots light/dark under `docs/screenshots/070/`. Not covered in the browser: a real camera, HEIC in Safari, pinching (`docs/ops.md`).
- **069 specs (`quick-add.spec.ts`, `desktop-quick-add.spec.ts` at 1440×900, plain `e2e_reset`):** KEY `test_usual_expense_takes_at_most_3_taps` counts every `click` from the groups list (group, Add, Save) and types with `keyboard.type`, so a lost cursor fails it; Mercato is seeded 70/30 in Groceries behind a newer Taxi, so neither the start category nor a default split can give 875/375. Double taps, Enter and Ctrl+Enter are held for 700 ms and counted at the server. `undo()` waits for the DELETE before reading balances (ticket 078). `/add`: last group, a group left since, signed out, reload. Screenshots light/dark under `docs/screenshots/069/`. Not covered in the browser: the real home-screen shortcut and the soft keyboard (`docs/ops.md`), a foreign expense copied with Add again (vitest).
- **060 specs (`bank*.spec.ts`, `bank-formats.spec.ts`, `desktop-import.spec.ts`):** there are no built-in banks, so `e2e_reset --with-bank-formats` gives Alice the formats "Revolut" (the `revolut_*.csv` fixtures: date "Completed Date", signed "Amount", fee "Fee", keep State COMPLETED) and "Wise" (the real 2026-12 Wise shape: "Created on", "Source amount (after fees)" with Direction OUT/IN/NEUTRAL, keep Status COMPLETED, bank row id "ID", hints "Category"/"Note"), and Bea her own "Wise". Specs that import a file choose Alice's format first; `bank.spec.ts` also proves the import page lists only the viewer's own formats.
- **061 specs (`bank-split-payments.spec.ts`, `desktop-bank-split-payments.spec.ts`):** `e2e_reset --with-split-payments` gives Alice "Wise split" (the Wise shape plus fee "Source fee amount" and the shop roles "Target amount (after fees)"/"Target currency", merge on) and stores 30,000 VND/EUR on 5–6 Nov 2026 and 36 THB/EUR on 9 Nov; the file is `e2e/fixtures/wise_split_payments.csv` (a copy of the backend fixture).
- **044 specs (`long-text.spec.ts`, `password-reset.spec.ts`):** `e2e_reset --with-long-text`
  adds to Home one expense of 12,345.67 paid by Alice, split equally, dated today (Rome), whose
  description is the unbroken 60-character `LONG_SHOP`, under the seeded category with the
  longest "Parent › Child" label (`longest_category()`); a monthly rule and a budget with the same
  text, amount and category; and a staged Revolut row of 12,345.67 for that shop uploaded by
  Alice (so the review card is the "possibly added by hand" one). The spec visits Expenses,
  Balances, Recurring, Insights, Settings and Bank import at 390 px with
  `expectNoHorizontalScroll`, checks the texts are really on those pages, and saves one PNG per
  page under `docs/screenshots/044/`. `forgot-check-inbox` now creates a group through the UI
  right after "Save and sign in" with no reload: the first POST after a sign-in that rotated the
  CSRF token must succeed.
- **Throttles under `E2E=1` (044):** the per-IP sign-in throttle is raised on purpose to
  `100000/min` in `settings.py` (the suite signs in about 60 times per run;
  `test_auth_throttle_is_raised_only_under_e2e`), and nowhere else (`10/min`). The email limits
  (5 per hour per address and per IP) are not raised: they live in `accounts_emailrequest`,
  which `e2e_reset` truncates before every test (`test_e2e_reset_empties_the_email_limit_table`),
  and no spec sends more than 3 links.
- **036 specs (`solo.spec.ts`):** `e2e_reset --with-solo` adds `solo@example.com` ("Sol", fixture password) with no group. Sol creates "My spending" as "Just me (personal tracker)" — the first group, so it is Sol's main group — lands on Expenses with no Balances tab and "Spent this month", adds 12.50 "Book" with the four fields (no Who paid / Who it's for), sees "Home + linked trips · my spending" in Insights and "just you" in the groups list, then adds the placeholder Zoe in Settings (note shown while solo): the Balances tab appears and "Book" stays "personal". `expectNoHorizontalScroll` at every screenshot; PNGs (light) under `docs/screenshots/036/`. Not covered in the browser: bank review Add/Skip, the solo recurring sheet, the stale-sheet switch after a 400, a one-person Splitwise CSV (vitest and backend tests cover them).
- **056 specs (`groups-list.spec.ts`, `desktop-groups-list.spec.ts`):** `e2e_reset --with-group-list` gives Alice (and Bea, in every group) Lisbon (an open balance, 2025-05-01 → Active), twelve settled trips with one personal expense each (`GROUP_LIST_SETTLED`, six in 2024 and six in 2025, created 2023-01-01 so only activity could make them Active) and Oslo (settled, hidden by Alice only); every kind from `default_kind` (`trip`). The phone spec checks main first with "Main · Home", Active, "Settled · 12" collapsed and "Hidden · 1"; the filter sheet (Trip + Settled + 2024 → "Settled · 6"), Clear all; Settled expanded and still expanded after a reload; Bergen gets a shared expense dated in 2024 and moves to Active; Cork hidden from its settings, then Unhide from the Hidden section. The desktop spec checks the same through the tables, the filter row (Trip + 2025 + Settled), the sidebar's year buckets ("2025 · 6"), Hide/Unhide buttons in the tables, Pisa back in Active after an open balance, the sidebar search, and the type select in Settings → Group. PNGs light/dark at 390×844 (`phone-*`) and 1440×900 (`desktop-*`) under `docs/screenshots/056/`. Not covered in the browser: the "comes back after a deletion" rule and Hide per person (pytest), the guest view (vitest/pytest).
- **059 specs (`desktop-sidebar-search.spec.ts`, `desktop` project at 1440×900, plain `e2e_reset`):** KEY `test_expenses_page_has_one_search_box` counts the `input[type=search]` outside the sidebar on `/g/1/expenses` (exactly 1, the top bar's), types "Rent" over two seeded rows (URL `q=Rent`, 1 row, chip “Rent”), then Clear all (box, URL and both rows back); `test_sidebar_width_survives_a_reload` creates the solo group "Weekend in Saint-Jean-de-Luz" (cut at 248 px), drags the handle to 400 px, reloads (400 px, name whole), checks the nav ends where the top bar and main begin (also with the Add expense panel open), double-click → 248 px; `test_sign_out_from_the_sidebar` finds Sign out in the sidebar on Expenses, Insights and `/settings`, none in the groups header, and signs out from Insights. Screenshots light/dark under `docs/screenshots/059/` (`wide-sidebar`, `expenses-one-search`, `sidebar-account`). Not covered in the browser: the narrow-window cap, keyboard resizing, a cancelled drag and the guest sign-out warning (vitest covers them).

## Push notifications (ticket 033)

`playwright.config.ts` gives the backend a throwaway test-only VAPID pair so Settings shows
Notifications. In E2E mode `accounts/push/webpush.py` never contacts a push service.
`notifications.spec.ts` grants the `notifications` permission and replaces
`PushManager.prototype.subscribe/getSubscription` with a fake subscription (endpoint
`https://fcm.googleapis.com/fcm/send/e2e-fake`, kept in localStorage so a reload still sees it).
Not covered: a real push service delivering, and the OS showing the notification.

## Splitwise API import (ticket 046)

Under `E2E=1`, `importers/splitwise/client.py:client_for` returns `E2EFakeClient`
(`importers/splitwise/e2e_fake.py`), which serves the recorded groups in
`importers/splitwise/e2e_fixtures/splitwise.json`: "Casa" (7100: Ann Rossi = the key's owner, Bea
Bianchi; 3 expenses, 1 payment, 1 deleted) and "Lisbon trip" (7200: plus Luca Verdi). The key
`e2e-good` works, `e2e-bad` answers `splitwise_key_invalid`, and `e2e-busy` answers
`splitwise_rate_limited` (60 s). Outside E2E mode the module is never imported.
`tests/test_importers_splitwise_api_import.py::test_e2e_fixture_groups_import_with_matching_balances`
keeps the recorded data consistent with the balance check. Not covered by e2e: the real
Splitwise API, a real 429 from it, and a Cloudflare 524 (vitest covers its message).
- **058 specs (`import.spec.ts`, `categories.spec.ts` on the phone; `desktop-import.spec.ts`,
  `desktop-categories.spec.ts` at 1440×900):** plain `e2e_reset`. The reset now keeps the default
  category tree with its ids and drops household categories (`ledger_category` is emptied by the
  `TRUNCATE … CASCADE` through `Category.owner`, so `wipe()` copies the default rows aside and puts
  them back). Import: reached from the groups header *Menu* / the sidebar, not from group settings;
  `/g/1/splitwise-import` and `/import/splitwise` redirect; two Splitwise groups (fake Casa 7100
  into Home, Lisbon 7200 into a new group) imported in one run from `/import` on desktop (the
  phone run is `splitwise-api-import.spec.ts`, now opened from the menu). Categories: "Pets › Vet"
  added in Settings → Categories, picked in the add sheet (phone) and the bulk "Change category"
  (desktop), Insights shows "Pets", the merge dialog says "Move 1 expense…", archive hides it from
  the picker and the row keeps "Vet"; Bea sees it. Screenshots light/dark under
  `docs/screenshots/058/`. Notifications moved to `/settings` (`notifications.spec.ts`).

## Offline (ticket 073)

`offline.spec.ts` (phone) and `desktop-offline.spec.ts`, with the kit `e2e/offline.ts`:

- `context.setOffline()` does not reach the service worker's own requests in Chromium. So each test has a `Device`: a browser with its own profile folder (closing it is a real close) that talks to
  Django through a small proxy, `Line`. `line.down()` closes the proxy, `line.break(...)` loses an answer after the server has finished, answers 500 or 502, or holds a request.
- `Server.as(email)` asks Django directly, past the proxy: what the server really has.
- After `line.up()` the app finds the server by itself within 30 seconds; `backOnline()` also fires the browser's `online` event, so the other tests need not wait.
- `dumpStorage()` reads every IndexedDB store, Cache Storage and both storages as text. A test that looks for "nothing left" must first show that the same search finds the marker words before.
- Not covered: a real iPhone, a real change between networks, a full disk (vitest only).
