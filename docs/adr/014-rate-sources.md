# ADR 014 — Where exchange rates come from (049)

Status: accepted (ticket 049, plan `docs/specs/049.md`).

## Context

Rates were ECB-only (ticket 004). Kamran's five-year Splitwise history has BGN after
2025-12-31 (Bulgaria adopted the euro; the ECB stopped publishing BGN) and VND (never published
by the ECB), so the imports stopped on `no_rate`.

## Decisions

1. **Fixed euro conversion rates live in code only** (`rates.EURO_CONVERSION_RATES`: SIT, CYP,
   MTL, SKK, EEK, LVL, LTL, HRK, BGN). On and after the adoption date the lookup answers from the
   table with no query; before it the currency is an ordinary ECB currency. They are never
   stored: a stored copy would be a second truth that could disagree. `GET …/rate/` reports such
   a day as `source: "fixed"`.
2. **A second source only for currencies the ECB does not publish** (`rate_sources.ECB_CURRENCIES`
   is the pinned list; `fetch_ecb_rates` logs a WARNING when the ECB's list differs). The
   provider is the open `@fawazahmed0/currency-api` daily files (EUR base, history from
   2024-03-02), jsDelivr first, Cloudflare Pages as fallback.
3. **Precedence ecb > secondary > manual.** One row per (date, currency). The ECB upsert
   replaces any row; a provider value fills a gap or replaces a `manual` row, never an `ecb`
   one; a typed rate only fills a day nothing holds. So a typed rate (or a typo) is never
   permanent: the next fetch that reaches the provider for that day replaces it.
4. **Manual rows are global and last-resort.** `ExchangeRate` is reference data shared by every
   group, so a rate one person types during an import also answers that day for every other
   group's lookups (Home analytics, `GET …/rate/`, other imports) until a provider value replaces
   it. Stored expenses never change: each keeps its own `rate_used`. Only figures computed at
   read time — the Home/Insights cells of that day — move to the provider value once it arrives.
5. **A manual row answers only its own date.** `ecb` and `secondary` rows keep the 7-day carry
   (weekends, holidays); a typed rate never carries into unrelated expenses.
6. **Imports fill their own gaps before converting** (`rates.ensure_rates`, called by the API
   import, the CSV import and `import_splitwise`; never by the read-only `check_splitwise`).
   Network runs with no transaction open. On a web request all rate downloading shares one
   **30 s deadline** (`REQUEST_RATES_BUDGET_SECONDS`) that bounds the whole of every download,
   not each socket read; what is not fetched by then is asked for (`rates_missing`), never a
   timed-out request. The commands and the daily job have no deadline.
7. **Typed rates are stored by the import, inside its transaction**, one row per missing day the
   entry covers; a refused import stores none. The preview stays read-only and applies typed
   rates in memory only where the table has no answer.
8. A non-EUR, non-fixed group currency (a VND trip) is fetched on every row date because Home
   converts every cell of a linked trip; days still missing are reported
   (`home_rates_missing`), not prompted, since the import itself does not need them.

## Consequences

- Two concurrent imports with different typed rates for the same day: the first one's row wins
  (`DO NOTHING`); the second maps with the stored row because the in-memory rate is used only
  where the table has no answer, so both agree with the table.
- A provider outage costs at most 30 s per request and turns into the manual prompt.
- A bad typed rate is found and deleted by hand (`docs/ops.md` "Exchange rates").
