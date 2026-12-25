# ADR 023 — Found subscriptions: fixed rules, stored answers, computed figures

Status: accepted (ticket 066).

## Finding

- Plain rules in `ledger/services/recurring_finder.py`, no learning. Same shop = same `merchant_key`; amounts
  are compared in the **original currency**, so an exchange rate is never a price change.

| | Weekly | Monthly | Yearly |
|---|---|---|---|
| Day tolerance | ± 2 | ± 4 | ± 10 |
| Payments needed at one price | 3 | 3 | 2 |
| Same price as the payment before | to the cent | within 3 % | within 3 % |
| Equal payments that make a price fixed | 3 | 6 | 2 |
| Stopped when overdue by more than | 3 days | 15 days | 182 days |

- The 3 % is between **neighbours**. Against the lowest amount, a dollar price booked in euros drifts out of
  the band within a year and would be reported as a price change.
- A **fixed** price (every payment equal) sees a change of 1 % already, so a 2 % rent rise is reported.
- A run is refused when the shop has more *other* purchases in the same time than the run has payments. Without
  it, three receipts of about the same size, a month apart, make groceries "monthly".
- Two payments a month at one price look like two monthly subscriptions, and are shown as two.

## Answers

- `SubscriptionAnswer` stores what a person said (`tracked`, `dismissed`, `rule`) and an anchor that names the
  payments: currency, frequency, first date, first amount. **No figure is stored**; the newest amount, next date,
  price change, stopped and yearly cost come from `follow` on every read, so an edited expense can never leave
  a stale one behind.
- "Not recurring" is per **shop**. Keyed by amount, the next price rise would bring the suggestion back.
- An answer whose rule was deleted is ignored. Its payments can be suggested again, and that gets a new answer.

## Counted once

`tracked.counted` is the only place that says which tracked payments are in the yearly total. A rule typed by
hand stands for one when shop, frequency, usual day (within the tolerance) and amount (at most 1.5 times away)
agree. The day is what separates a price rise from a second subscription in the same shop. It is compared in a
fixed 31-day month: clamped to the current month, a rule on the 31st would match more in February, and the total
would change with the calendar.
