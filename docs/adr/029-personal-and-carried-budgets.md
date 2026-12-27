# ADR 029 — Personal budgets are private, and what is carried over is computed

Status: accepted (ticket 071).

- **A personal budget is a `Budget` with an `owner`.** It lives on the main group like every budget, so its category, currency and
  linked trips are Home's. It exists only while that group is its owner's Home: after changing the main group or losing
  access it is shown to nobody and warns nobody, and it returns with them (ADR 016).
- **Hidden means the same answer as "does not exist".** `services.budgets.visible` is the only place that says who sees which budget;
  `tests/test_budgets_private.py` lists every file that may read the table and why. Also the category merge, the category labels, the
  export and the push messages say nothing about somebody else's private budget. A merge still moves or drops it, silently.
- **A shared personal budget is counted through the viewer's Home** (ADR 021). Counted through its owner's it would reveal a trip the
  viewer is not in. So owner and viewer can see different amounts on one budget.
- **What is carried over is never stored.** It is computed from the months before, so a corrected old expense corrects all later months. The
  switch is stored per month beside the limit, because it needs the same history. The month it is switched on receives nothing.
- **Old expenses never warn.** The daily job also computes the state without expenses that were entered after the month they are dated in had ended
  (Rome), and sends the lower of the two. The rule looks at the expense, not at the day the job runs: otherwise an import on the last day of a month
  would warn one day later. The price: whoever imports each month's bank file in the next month is warned late, or not at all, after an overspent
  month. The figures on screen are always the real ones.
- **A carried overspend alone sends nothing** until something is spent in the new month: it was last month's news.
- **A yearly budget has a pace, not a projection.** One insurance payment on 5 January would project to 73 times itself.
- **A personal budget is deleted with its owner's account** (`CASCADE`), another exception to "soft delete only", like ADR 012's.
