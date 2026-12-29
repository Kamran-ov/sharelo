---
id: 083
title: Settle up — open the payment app with the amount, and a friendly reminder
status: in-review
risk: normal
depends_on: [082]
pr: 139
---

## Goal
Going from "you owe 34.20" to having paid it, without typing the amount and account by hand.

## Scope
1. **My payment details** in Account, all optional: Revolut name, Wise name, PayPal.Me name, IBAN with account holder.
   One sentence says who can see them.
2. **Who sees them**: only a person who owes this person money in a common group, at the moment of settling. Not in the
   member list, not for other guests, not in exports of other people.
3. **Pay** on Balances: opens the payee's payment link with amount and currency where the service supports it, otherwise
   opens it and copies the amount. The plan checks each service's current public link format in its documentation and names
   the source; a service whose format cannot be confirmed is left out. IBAN: copy buttons and, for EUR, the standard
   European payment QR code.
4. **Opening a link records nothing.** Back in the app it asks "Did you pay 34.20 to Joris?" -> Yes records the settlement,
   No changes nothing. The payment itself is always made and confirmed in the bank's app.
5. Links are built only from a checked name and a fixed address per service. No free links.
6. **Remind**: a friendly text with amount and group, shared through the phone's share sheet, so it works for people without
   an account. For people with an account also a push, at most one per person and group every 3 days. They can turn it off.
7. Changing payment details needs the password again and sends an email to the owner, because a changed IBAN is how money
   gets stolen.

## Acceptance
- Payment details are not in any response for somebody who does not owe that person (pytest, KEY).
- Opening a payment link leaves balances unchanged (e2e, KEY).
- "Yes" tapped twice, or on two devices, records one settlement (pytest).
- IBAN check digits are tested; a name with `/`, `?` or `:` is refused (pytest).
- QR content matches the standard for a known example (pytest).
- Second reminder within 3 days is refused with a clear message (pytest).
- Changing the IBAN without the password: refused; with it: one email (pytest).
- Screenshots light/dark, both viewports.
