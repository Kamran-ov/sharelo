---
id: 049
title: Exchange rates beyond the ECB — fixed euro conversion rates, a second source, manual fallback
status: in-review
risk: risky
depends_on: [048]
pr: 71
---

## Goal
Every expense in Kamran's 5-year Splitwise history converts to EUR, so the import never stops
on `no_rate`. Data seen in his account (read-only check, 2026-12-05):
EUR 3797 · BGN 2584 (2021-03-31 → 2026-02-05) · THB 298 · VND 248 (2026-04-03 → 2026-05-12) ·
PHP 163 · PLN 61 · GBP 55. ECB history (`fetch_rates --since 2015-01-01`, 94,477 rows) covers all
except: BGN after 2025-12-31 (Bulgaria adopted the euro on 2026-01-01; the ECB stopped
publishing BGN) and VND (never published by the ECB).

## Scope
1. Fixed conversion rates (pegs that became the euro): table in code
   `EURO_CONVERSION_RATES = {"BGN": ("2026-01-01", "1.95583"), …}` with source comments. For a
   currency in this table, on or after its date the rate is the fixed value, no lookup.
   Include the other currencies that adopted the euro at fixed rates (e.g. HRK 7.53450 from
   2023-01-01) so old trips convert too.
2. Second source, only for currencies the ECB does not publish (VND and any other non-ECB code):
   a free provider with dated daily history and no key — first choice the open
   `@fawazahmed0/currency-api` files on jsDelivr (date-pinned URLs, EUR base); the builder
   verifies history availability for 2026-04/05 VND before relying on it and documents the URL
   pattern. One module, stubbed in tests. Rates stored in the same `ExchangeRate` table with a
   `source` column (`ecb` / `fixed` / `secondary` / `manual`); ECB rows always win for ECB
   currencies.
   - `fetch_rates --currency VND --since 2026-04-01 --until 2026-05-31` fills a range.
   - The importers (019, 035, 046) call a single `ensure_rates(currency, date_from, date_to)`
     before converting: missing ECB-published days → fetch ECB; non-ECB → secondary; so an
     import fills its own gaps instead of failing.
3. Manual fallback: when neither source has a day, the import preview lists the currency and
   dates and lets the user type one rate for the range (stored as `manual`, applies to those
   days only); Import stays disabled until every row has a rate. Same for a new manual expense
   in a non-covered currency (already in 004/012; reuse).
4. The daily job also refreshes non-ECB currencies that appear in any group or recurring rule.
5. `docs/ops.md`: how rates work, sources, and the commands.

## Out of scope
- Paid FX providers, intraday rates.

## Acceptance
- BGN on 2026-01-15 converts with exactly 1.95583 with no table lookup; BGN on 2025-12-31 uses
  the ECB row (KEY pair: removing the peg rule makes the 2026 conversion fail with no_rate).
- With the secondary source stubbed, VND on 2026-04-10 converts; ECB currencies never use the
  secondary source even when it has a value (test).
- Import preview with a currency missing from both sources shows the manual-rate prompt; after
  entering it, Import enables and the stored rows have source `manual`.
- `ensure_rates` fetches only missing days (query/calls counted in tests).
- After release, Kamran's API import of the VND/THB/PHP groups shows no `no_rate` (REPORT asks
  him to verify).
