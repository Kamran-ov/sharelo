# ADR 037 — A finished trip: when it is over, who counts, what a shared file hides

Status: accepted (ticket 082).

- **One date says when a trip is over:** `finished_from`, from `services.trips.spans`. With a last day it is the day after. Without one it is 14 days after the last expense, by the date of the
  expense, and only when something counts per day: a flight and a hotel alone are a trip that is still to come.
- **The phone compares it with its own date**, in the card, on the summary and in Compare trips (`lib/trip.ts:isFinished`). The routes send the date together with the figures. So a phone in Bangkok
  that is offered the summary never lands on "comes tomorrow". Only the groups list is decided by the server, because its sections are; it can be a day apart from a phone far away.
- **The total is every expense of the group**, also the flight bought in spring and the fine that came later. That is what the trip cost, and it equals Insights over `from … to`. Only the days follow the
  trip's dates. The span of all expenses would make "per day" far too low.
- **Per person per day counts everybody with a share in at least one expense, for all days.** The app does not know who was there when. A guess from the shares would change with every dinner. The page
  says who is counted, and each person's row has their own figure.
- **No second calculation.** `services.trip_summary` has no query and no sum of its own that Insights or the card also shows; a test reads its source for that. Compare trips and the summary share
  `averages`, `spans` and `sharers_by_group`.
- **Compare trips converts each day at its own rate** into the main group's currency, only to sort and beside the trip's own amount. A missing rate costs that amount, never the row.
- **Hidden means never written.** Page, image and print view show one `ReviewModel` (065), which is built with the choices already made. While names are hidden, the biggest expenses show their category:
  masking the members' names would leave "Dinner with Carla". Personal budgets are not in the model at all, so they cannot be exported.
- **Dismissing the card is remembered on the device**, under the group and `finished_from`. A table for one card is not worth it, and the summary stays in the trip's settings.
- **A finished and settled trip goes to Settled at once**, not 60 days later. It comes back when a balance opens.
