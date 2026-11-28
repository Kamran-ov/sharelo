---
id: 030
title: Merchant memory — bank imports suggest description, category and split from history
status: in-review
risk: normal
depends_on: [021]
pr: 42
---

## Goal
After a few imports, a bank row like "ESSELUNGA SPA 4417 MILANO" arrives already filled in as
"Mercado — Groceries — 50/50", learned from what we chose before for the same seller. Level 1:
category (and split) suggested from previously marked rows. Level 2: the description we used
before is suggested too. Every suggestion can be changed with one tap.

## Scope
- Merchant key: `merchant_key(raw_text)` — pure function: lower-case, strip card numbers,
  long digit runs, dates, city suffixes and payment-processor prefixes (`sumup *`, `zettle_*`,
  `paypal *`, `sq *`), collapse spaces. "ESSELUNGA SPA 4417 MILANO" and "Esselunga S.p.A. 0921"
  → "esselunga". Table-driven tests with at least 25 real-looking examples.
- `MerchantMemory` per group: merchant_key, last description used, category, preset + params,
  times_used, last_used_at. Updated automatically every time a bank row is resolved as Shared or
  Personal (no "remember" tap needed) and when a manual expense's description matches a known
  merchant key.
- Suggestion order for a new bank row: explicit ShopRule (021) > MerchantMemory (most recent
  choice) > Uncategorized + category default. The suggestion carries its source
  (`rule` / `history` / `none`) and how many times it was used.
- Review list (021 UI): description field pre-filled with the remembered description (raw bank
  text shown small underneath), category chip and split pre-selected, a small "from history ·
  used 7×" hint; changing any of them updates the memory when the row is resolved.
- Manual add sheet: typing a description that matches a merchant key pre-selects its category
  (extends 012's suggestions).
- Settings → "Shop rules" page also lists learned merchants (key, description, category, times
  used) with Forget and "Make it a rule".

## Out of scope
- Machine learning, fuzzy matching across different merchant keys, sharing memory between
  groups.

## Acceptance
- `merchant_key` table test passes for all examples (KEY: a new example that must map to
  "esselunga" proves the card-number stripping; removing that step fails it).
- First import: row resolved as "Mercado / Groceries / 50/50". Second import with the same
  seller (different card digits): pre-filled with exactly those three values, source `history`.
- A ShopRule for the same merchant wins over memory.
- Changing the suggestion on resolve updates the memory; Forget removes it.
- e2e (screenshots): two consecutive fixture uploads; the second shows the pre-filled row and
  the "from history" hint.
