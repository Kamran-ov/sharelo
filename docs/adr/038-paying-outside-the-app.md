# ADR 038 — Paying outside the app: who sees payment details, and one record per payment

Status: accepted (ticket 083).

## Who sees them

- **Only somebody the group's suggested payments send to that person, at the moment they ask.** `ledger/services/pay.py:details` is the only place that shows one person's details to another. Not "anybody with a negative balance":
  with three people a debt can go to somebody else, and then there is no reason to see the IBAN.
- **Guests who owe see them too.** They are the ones without another way to pay. Everybody in a group may add expenses, so a member or guest can make up a debt to see an IBAN. The made-up expense is visible to all, and Account says
  who can see the details.
- **A table of its own** (`accounts.PaymentDetails`), so no answer about a profile carries them by accident. `test_only_listed_modules_touch_payment_details` lists who may name it.
- **`balances/` does not say who has entered details**, and the refusal `no_debt` reads the same with and without them.
- They are in the owner's own data export, go with the account, and are readable in the database and its backups like everything else.

## Changing them

- **Every change needs the password** (or Google), the first entry and removing too. A changed IBAN is how money gets stolen, and so is one entered by somebody else where there was none.
- **The mail to the owner is sent inside the transaction.** If it cannot be sent, nothing changes, because the warning is the protection. The other way round, a commit that fails after the mail went out warns about a change that did not
  happen. That is the safe direction. The mail names the fields and never the values.

## Links

A link is built only for a service whose help prints the address, from a fixed address and a name of letters and digits. Checked on 29 December 2026:

| Service | Used | Source |
|---|---|---|
| PayPal.Me | `https://paypal.me/<name>/34.20EUR` | Help "What is PayPal.Me?", `https://www.paypal.com/nz/cshelp/article/what-is-paypalme-help432`: "You can request a specific currency by adding its code to the amount. To ask for Australian Dollars, for example, you would use PayPal.Me/DiaRusso/25AUD." PayPal refuses automated readers, so this **came through the quote of a web search**. Currencies: `https://developer.paypal.com/api/rest/reference/currency-codes/`, read directly |
| Revolut | no link: name and amount are copied | The help describes a "Revolut.me link" and does not print its address |
| Wise | no link: name and amount are copied | The help describes a "Wisetag link" and does not print its address |

- The real confirmation of PayPal's format is the first production check of 083.
- **Found, and not used:** `https://revolut.me/<Revtag>` (the page served there has the route `/:username`) and `https://wise.com/pay/me/<Wisetag>` (wise.com answers with its page `/pay/me/[nickname]`). An address read from a running page is
  not documentation (plan review 1). Once the help prints them, each is one line in `pay.ADDRESSES`. Neither documents an amount for personal accounts.
- PayPal's link has no amount for currencies it takes without decimals (HUF, JPY, TWD) or only inside one country (BRL, CNY, MYR); then the amount is copied.

## The QR code

EPC069-12 version 3.0, version 002 of the code. That lets us leave out the bank's BIC, but only inside the EEA. So an IBAN from elsewhere, GB and CH included, gets no code instead of one that some banks refuse. The content is made
on the server (`segno` draws it), where the other money rules and their tests are.

## One record per payment

- **Opening a link, copying or scanning records nothing.** The app asks afterwards, and only Yes writes.
- **The id comes from what both devices saw**, not from the device as in ADR 030: two phones with the same debt would make two ids for one payment. `after` is the newest settlement from the payer to the payee, undone ones included, and the
  row gets `external_id = "pay:<from>:<to>:<after>"`. After a payment `after` is another one, so the next debt of the same amount is a new payment.
- **A payment recorded in between by anybody is an answer too:** then Yes is refused with its amount and date, and the person decides whether there was a second one.
- **The question is kept on the device for 7 days**, without any payment detail, because a phone may throw the page away while the bank's app is open.

## Reminders

At most one notification per person **reminded** and group in 72 hours, whoever sends it, so two creditors share it. `NotificationSent` holds one row per person and group whose time is replaced after 72 hours, in one statement. When no
device took the notification the row is deleted: one it replaced was too old to count, so the limit is as it was before.
