# ADR 035 — Look ahead: spent + known + everyday, and nothing twice

Status: accepted (ticket 080). Replaces the projection of 027.

- **The old projection multiplied.** Total × days in the month / days passed counts a rent paid on the 1st thirty times. It is gone everywhere, for the year too:
  two forecasts that disagree are worse than none. A year has no forecast; a yearly budget keeps its pace (ADR 029).
- **Known payments are cells.** A payment that is still to come is built as the same `home.Cell` a real expense is read as, one per occurrence and member. So a person,
  Paid, a budget's categories and linked trips filter it exactly as they filter spending, and people add up to everyone.
- **A payment is in one part.** A rule's dates start at its cursor (`next_date`), a tracked payment's after its newest payment, also when that is in the future. An expense typed for a rule's date
  takes the date away (same shop, tolerance and factor 1.5 of ADR 023). The rule still records its own later; that gap of 066 is not hidden, only not forecast.
- **A row waiting in bank review is no expense yet, so it is Known**, with its own amount, and only for its uploader. Rows are private (020): another member's answer is byte for byte
  the same with and without them. The two can therefore see different ends.
- **One-off purchases are left out, by a rule anybody can check:** at least 20 % of an average month of everyday spending, and nothing half as large in another of the months. Yes or no per
  expense, judged once on the whole scope, so people, categories and budgets leave out the same ones, and the card names them. A median or a cap per person would not add up.
  The price: a household with almost no data in two of the months has many "one-offs" and a low estimate. The card lists them, and the range says little then.
- **Payments that look recurring but are unanswered are in neither part.** Spread over the days, an untracked rent is wrong all month. The card says how many there are, because the end is too low by them.
- **The range** is how far one month alone would be from the estimate, and never more than the estimate. **The usual month** is the middle total, so a trip or a sofa does not move it.
- **A missing rate** for a planned foreign payment fails the card (`no_rate`), but not the budgets: they are shown without an expected end.
