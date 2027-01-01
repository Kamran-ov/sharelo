# ADR 036 — Trip mode: what can still be spent today

Status: accepted (ticket 081).

- **The phone's date decides, and the server cannot know it.** So `GET groups/{id}/trip/` answers with one row per date, for every date it can be on earth now and two weeks more, and the
  device takes the row of its own date. A parameter `?today=` is simpler, but saved answers are kept by address (ADR 030): after a night without internet the address would be new and the card empty.
  With rows the card shows the new day from the last known expenses. No money is calculated on the device.
- **Two parts, one rule.** Paid in advance = dated before the first day, or filed under the default categories Plane or Hotel. Everything else counts per day. `Expense.per_day` overrules it.
  `services.trips.advance_reason` is the only place that knows the rule. Own categories are not recognised; the choice on the expense is for them. The card lists what was counted as paid in advance and why.
- **An expense dated later is taken off now**, on its own line. The ticket's formula does not name it, but the money is gone, and the card would offer it again every day until then.
- **Rounded down, never negative.** The shares of all days together are never more than there is. Overspent is said as "over by", in two kinds: over for today, and over the whole budget.
- **Average and plan look at finished days.** A morning without expenses would otherwise make every trip look cheap.
- **A table of its own.** `Budget` needs a category, a period and the main group, and all its readers (alerts, merge, look ahead) would have to leave trips out. `TripBudget` follows ADR 029:
  hidden means the same answer as "does not exist", and `services.trips.visible` is the only place that says who sees what.
- **The owner is an account, not a member.** A guest's name can be freed and taken by somebody else, who would then read the budget. So guests see the whole group's budget and cannot have one.
  For the same reason a group of one has a personal budget only: whoever joins later does not see it.
- **A missing rate only costs the second line** (the amount in the local currency), never the card.

## Addendum (ticket 091): a budget for everyone before anybody joined

- A new group always has one person, and the create page offers a budget for everyone. `POST groups/` therefore accepts it: the person typed it into a field with that name, so the reason above
  (somebody would see what was set for oneself) does not apply. **The settings still refuse a new one in a group of one.**
- While such a budget exists, a group of one has the views "Everyone" and "Me", and its settings show the field, so that it can be changed or removed.
- Group, type, dates and budgets are one transaction, `trips.create_group_with_trip`. Trip values with another type are refused, not dropped.
