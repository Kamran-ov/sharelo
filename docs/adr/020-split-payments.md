# ADR 020 — One payment paid from several balances

Status: accepted (ticket 061).

## Context

A bank with multi-currency balances (Wise) pays a card payment from two balances when the local
one is too small, and writes one line per balance under the same id. Until 061 that refused the
whole file (`reference_not_unique`).

## Decision

- **Stage parts, merge in review.** Each line is its own `PendingBankRow` (part n/N, `bkpart:`
  id per ADR 010 addendum, shared `payment_key`), so every part keeps the 020 duplicate guard and
  Split needs no re-staging. `merged` (staged from the format's `merge_parts`, default on) says
  whether review shows the payment as one row (its part 1) or part by part. Split / Merge back
  flip it on every part (server state, so phone and desktop agree); only while all parts are
  pending, and a merge only when all N are present.
- **One expense, every part counted.** `payments.merged_amount`: each part (fee included) in the
  group currency at its own day's rate (`rates.convert`), summed. Original: the shop total when
  every part has a shop amount in one currency, else the largest part's currency (all parts
  expressed in it); none when that currency is the group's. `rate_used` is the rate on the stored
  8-decimal grid that reproduces the exact sum (`rates.reproducing_rate`), so `rate_mismatch`
  never fires; when no grid rate reproduces it (originals above ~10^8 minor units), the next
  original is tried, then none. The amount is never rounded to fit a rate.
- **External id = payment key** (`bkref:<fid>:<ref>`). Undo soft-deletes it; a later merged
  decision revives it; a split decision uses each part's own id. A merged decision whose key is
  held by an expense no part points at is refused (`payment_key_held`).
- **Every decision path** (resolve, bulk, chosen, link, undo) locks all merged parts in id order
  and writes them together; parts 2…N are never offered on their own while merged
  (`payment_merged`). The 040 linked-expense index exempts only parts 2…N of a merged payment.
- **"part n/N"** marks a part decided alone, on the expense description only; the shop memory
  learns and relearns the text without it (`payments.labelled`/`unlabelled`).

## Trade-offs

- Grouping needs a Bank row id column: without one no line carries an id to share.
- The merged expense's rate is effective (fees included), not the day's market rate.
- A merged payment's "possibly added by hand" flag compares the merged original amount.
