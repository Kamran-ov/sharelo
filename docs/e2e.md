# Browser tests (Playwright)

`make e2e` builds the frontend and runs `playwright test` in `frontend/`. Playwright's `webServer` entries start
Django (`E2E=1 manage.py runserver 8001 --noreload`, after `e2e_prepare`) and `vite preview` (4173) and stop them
afterwards; never start either by hand. Since 015 a third entry, Django on 8002 serving `frontend/dist` itself
(no `e2e_prepare`: the 8001 entry prepared the shared `sharelo_e2e` database), backs the `served` project.

- **Database:** `sharelo_e2e`, separate from the dev database. `e2e_prepare` creates it if missing (needs CREATEDB,
  else it prints `createdb sharelo_e2e`) and migrates it. `e2e_reset` refuses unless `E2E=1` and the database name
  ends in `_e2e`; the settings refuse to boot in E2E mode on any other name or on a foreign `ALLOWED_HOSTS`.
- **Reset:** before every test, `e2e_reset` truncates all tables except `django_migrations`, `django_content_type`,
  `auth_permission`, `ledger_category` and `ledger_exchangerate`, then seeds the fixture below.
- **Fixture:** `a@example.com` / `password1234` ("Alice") and `b@example.com` ("Bea") share main group "Home"
  (EUR). "Rome trip" (EUR) belongs to Bea only, share token `e2e-rome-token`.
- **Fixture rows added in 012:** Home has one `CategoryDefault` for Uncategorized › General with preset `equal` (General is the category the add sheet preselects in a group with no expenses). `ledger_exchangerate` is not truncated, so the reset upserts USD 1.10 per EUR for today with `update_or_create` on `(date, currency)` and deletes every GBP row (GBP has no rate, which the no-rate test needs). A 100.00 USD expense stores `rate_used` `0.90909091` and `amount_cents` 9091.
- **013 specs (`balances.spec.ts`):** no change to the fixture. Trip tests make Alice join Rome trip through `POST join/<token>/` while logged in as her, then log in as Bea (`loginAs`); debts are seeded with `owes()` (creditor pays, preset `full_for_other`). The guest ("Gus") joins through the invite page in a second browser context.
- **014 specs (`recurring.spec.ts`):** `e2e_reset --with-recurring-run` (helper `resetFixture("--with-recurring-run")`) additionally seeds one rule in Home: "Rent", 95000 cents, monthly on day 1, paid by Alice, equal split, start 2026-01-01, then calls `generate_due(2026-01-15)` and `record_job_run("run_daily", 2026-01-15T07:13Z)` with those fixed literals. That leaves one expense "Rent" 950.00 dated 2026-01-01 and the rule's next date 2026-02-01. The fixture calls the two services the `run_daily` command calls instead of the command itself, because the command fetches ECB rates over the network. Specs that create a rule through the UI use the 1st of next month (computed once in the spec) as start date, never today.
- **027 specs (`insights.spec.ts`):** `e2e_reset --with-insights` additionally seeds, at literal dates, Home spending split 50/50 by Alice and Bea (`INSIGHTS_HOME` in `e2e_reset.py`; the Rent rows carry a "Rent" rule, so they are Fixed) and adds Alice to "Rome trip" with two July 2026 expenses (`INSIGHTS_ROME`). The spec opens `?view=month&period=2026-11`, so its figures never move with the clock: November 2026 = 1,672.80 (Fixed 950.00), October 2026 = 1,606.60, November 2025 = 1,300.00, year 2026 = 4,899.40, Rome trip 1,620.00 over 5 days. Only the "On track" card depends on today (shown while today is in the opened period); the spec does not assert it. Screenshots (light and dark, full page for the month, year, category and trip screens) go to `docs/screenshots/027/`; for full-page shots the spec makes the bottom nav static so it does not cover the page.
- **029 specs (`budgets.spec.ts`):** no change to the fixture. A budget applies from the month it is created in, so the spec cannot use the literal November 2026 of `--with-insights`: it seeds one 312.80 Groceries expense dated today (`seedExpense`, 50/50 Alice and Bea, so our shares are 312.80), creates budgets through Settings and opens the current month. Limits 400.00 → `ok` 78.2 %, 390.00 → `warning` 80.2 % "almost used", 289.70 → `over` "over by 23.10"; a "Food and drink (all)" budget of 300.00 shows on the category page as over by 12.80. Screenshots (light and dark) under `docs/screenshots/029/`. Not covered: past months' limit history and the Rome-month boundary in the browser (backend tests pin both), a trip expense in the browser.
- **031 specs (`subscriptions.spec.ts`):** `e2e_reset --with-subscriptions` adds the flatmate placeholder Flo to Home and four rules 50/50 Alice/Flo (Rent 950.00 monthly, Netflix 17.99 monthly, Insurance 240.00 yearly, and Gym 40.00 monthly **paused**), so the Subscriptions card shows 5,927.94 / year · 494.00 / month with three rows; and three shop expenses dated today (Rome) 50/50 Alice/Bea — "ESSELUNGA SPA 4417" (revolut), "Esselunga 0921" (wise), "Bar Mario" (manual) — plus a learned shop "Esselunga", so Top shops shows Esselunga 2 visits 100.00 and Bar Mario 15.00 in the current month (the page's default). The `--with-insights` seed is untouched. Screenshots (light and dark) under `docs/screenshots/031/`. Not covered in the browser: a linked foreign trip's rule, an ended rule, Year view (vitest and backend tests cover them).
- **017 specs (`claim.spec.ts`):** no change to the fixture. Alice creates "Flat" through the UI and adds Janet and Cami in Settings; claims, sign-up and guest sign-out run in fresh browser contexts (`browser.newContext`, 390x844), one per person. Screenshots under `docs/screenshots/017/`.
- **018 specs (`share.spec.ts`):** no change to the fixture. Web Share is stubbed with `addInitScript` on `Navigator.prototype.share`, recording each text in `sessionStorage` (so it survives the navigations of the freshness test); "no Web Share" deletes `share`/`canShare` the same way. The clipboard test relies on the config's `clipboard-read`/`clipboard-write` permissions. The image test creates a long-named trip through `POST groups/`, a guest "Carl" joins in a second context, and the downloaded PNG is saved as `docs/screenshots/018/summary-card.png`. Its debts are seeded with `full_for_other` (Alice pays for one debtor alone), which is why the two transfers (82.50 + 25.00) add up to the whole 107.50 total. Not covered: a real OS share sheet, `navigator.share({files})`, iOS Safari's gesture rule, a real plain-http phone.
- **021 specs (`bank.spec.ts`):** no change to the fixture. Alice uploads `frontend/e2e/fixtures/revolut_review.csv` (Esselunga 45.20, Farmacia Centrale 12.00, Transfer to Bea 100.00, all EUR) through the file input, then `revolut_review_next.csv` (ESSELUNGA MILANO 30.10) for the remembered-rule test; both are copies of `backend/tests/fixtures/banks/`. Rows start on Uncategorized › General with Home's `equal` default, so a changed split label (category default differing from the suggestion) is covered by the API test and vitest, not here. Screenshots under `docs/screenshots/021/`. Not covered: Wise files in the browser, `no_rate` and `duplicate_external_id` errors in the UI, editing a shop rule through the browser.
- **E2E mode:** `DEBUG` off, `ALLOWED_HOSTS` localhost only, plain-http cookies, no SSL redirect, auth throttle lifted.
- **Browser:** Chromium at 390x844. CI runs `npx playwright install --with-deps chromium` first (`@playwright/test`
  is pinned to 1.56.1). When the local Chromium is not the build that version downloads (the cloud image now ships a
  newer one), set `CHROMIUM_PATH` (for example `CHROMIUM_PATH=/opt/pw-browsers/chromium make e2e`); the config and
  `make icons` pass it as `executablePath`. Unset, nothing changes.
- **Screenshots:** each test writes `docs/screenshots/<ticket>/<test name>.png`, committed.
- **Google sign-in** is not covered (needs real Google).
- **015 specs (`pwa.spec.ts`, project `served`, baseURL 8002):** the `preview` project (all earlier specs, vite preview 4173) and `served` run in the same `make e2e`, one worker, so every `e2e_reset` is serial. `dist` is built once by `make e2e` and shared. The offline test cannot use `context.setOffline` (Chromium does not apply it to the service worker's own fetches, so the worker would still fetch the shell from the server); it runs through a forwarding proxy on 8003 that the test closes. Do not "simplify" this back to `setOffline`: the test would go green or red for the wrong reason. Not covered: a real phone install, `beforeinstallprompt` on real Chrome (vitest drives that branch), HTTPS/HSTS behind a tunnel.
- **023 specs (`design.spec.ts`, project `preview`):** no change to the fixture. The KEY test injects a style tag that overrides `--brand-primary`, `--font-heading` and `--radius-lg` (`!important`, so it also beats the dark media block) and asserts the computed values on the FAB, the Settle button, the active nav item, the group `h1`, the expense list card and the Login button, in light and dark (`emulateMedia`). `test_built_css_defines_no_token_twice` reads `dist/assets/*.css` from Node. Screenshots: `docs/screenshots/023/<screen>-{light,dark}.png` (login, join, groups, expenses, add-sheet, balances, recurring, settings). Running the whole suite rewrites the screenshots of earlier tickets with the new look; those are restored (`git checkout -- docs/screenshots/0??`) so each ticket keeps the evidence it was reviewed with. Not covered: real devices, iOS standalone, pixel comparison against the boards.

## Deployed version (ticket 024)

`BACKEND_ENV` in `playwright.config.ts` sets `SHARELO_COMMIT=e2e1234` and
`SHARELO_DEPLOYED_AT=2026-11-28T03:30:00Z`, standing in for the server's `.release.env`;
`version.spec.ts` asserts the Settings line "Version e2e1234, deployed 28 Nov 2026".

## Registration switch (ticket 025)

`BACKEND_ENV` sets `REGISTRATION_OPEN=true`: the specs create accounts through the UI. The
closed switch is covered by the API tests (`backend/tests/test_registration.py`) and, in the
browser, by `registration.spec.ts`, which rewrites `/api/me` to `can_register: false` with
`page.route` and checks "Create account" is gone.

## Emails (ticket 028)

`BACKEND_ENV` sets `E2E_MAIL_DIR` (`frontend/.e2e-mail/`, git-ignored). With `E2E=1` and no
`BREVO_API_KEY`, Django's file email backend writes every email there (the setting is required
in E2E mode; outside it the backend is the console). `e2e/mail.ts` has `clearMail()` (called in
`beforeEach`) and `latestLink(email, "/reset/" | "/verify/")`, which polls for the newest mail
to that address and returns the link's path; `password-reset.spec.ts` opens it with
`page.goto`.
