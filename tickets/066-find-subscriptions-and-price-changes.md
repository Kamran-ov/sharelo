---
id: 066
title: Find recurring payments by itself, and point out price changes
status: in-review
risk: normal
depends_on: [065]
pr: 103
---

## Goal
Recurring rules have to be typed by hand today. With years of history and bank imports, the app can propose them,
and can notice when a subscription becomes more expensive or stops.

## Scope
1. **Find**: from the expenses of a group, find the same shop or description with a similar amount at a regular
   interval (weekly, monthly, yearly; at least 3 times, yearly at least 2). Plain rules, no machine learning; the
   plan states the exact tolerance for days and amount.
2. **Suggestions list** on the Recurring page: name, amount, how often, last date, next expected date, cost per year.
   Actions: **Create recurring rule** (pre-filled, the user confirms), **Not recurring** (never suggested again),
   **Only track**: listed among subscriptions but creates no expense.
3. **No double expenses**: when a payment also arrives through bank import, creating an automatic rule would record
   it twice. In that case "Only track" is the default choice, with one line explaining why.
4. **Price change**: a tracked subscription whose newest amount differs from the usual one shows "11.99 -> 13.99
   since November, +24.00 a year". Exchange-rate movement in a foreign currency is not a price change: compare in
   the original currency.
5. **Stopped**: expected date passed by more than half an interval -> "Not seen since ...", and it leaves the
   yearly total.
6. The total "Subscriptions per year", on the page and in Insights, counts rules and tracked items once each.
7. Uses push notifications (033) for price changes only; can be turned off with the other notification settings.

## Acceptance
- Fixture with monthly, yearly, weekly, irregular and one-off payments: only the regular ones are suggested (pytest, KEY).
- Weekly groceries at one supermarket with varying amounts are not suggested (pytest, KEY).
- "Not recurring" stays away after new expenses arrive (pytest).
- Tracked item + bank import of the same payment -> one expense, not two (pytest, KEY).
- Same price in USD with a moving EUR rate -> no price change reported (pytest).
- Screenshots light/dark, both viewports.
