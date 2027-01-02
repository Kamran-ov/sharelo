---
id: 095
title: Read a receipt photo into the pantry (Claude API)
status: in-review
risk: risky
depends_on: [094]
pr: 157
---

## Goal
Take a photo of the receipt and the food is in the pantry. This ticket also builds the connection to the Claude API that 096
uses. It costs the operator money and sends data to another company, so limits and privacy come first.

## Scope
**Connection**
1. Key from the environment: `ANTHROPIC_API_KEY`. Server only: never in the browser, an API answer, a log, an error report or
   the database. **No key: every AI button is hidden and everything else works.**
2. Models from the environment: `AI_MODEL_RECEIPTS` (default `claude-haiku-5-5`) and `AI_MODEL_MEALS` (default
   `claude-sonnet-5-6`). Use the official Python package and structured outputs (JSON schema). Check names and limits in the
   current Claude API docs, not from memory.
3. **Who may use it**: only accounts the operator switched on, on the operator page (084). Off for everyone by default, so
   strangers can never spend the operator's money.
4. **Money limit**: `AI_MONTHLY_LIMIT_USD` (default 5) for the whole server, plus a daily number per account. The cost of
   each call is worked out from the tokens in the answer and stored without content. Count the highest possible cost
   **before** the call, so calls at the same time cannot pass the limit together. Reached: a clear message, nothing breaks.
   The operator page shows this month's cost and number of calls. Prices stand in one place with the date they were checked.
5. Time limit for each call, at most one retry, and no call inside a database transaction. A failure never touches the
   expense or the pantry.

**Receipt**
6. Button "Add to pantry" on a receipt photo (070), on a new photo in the pantry, and in "Finish shopping". Nothing is sent by
   itself: always a tap.
7. Result is a **review screen**: product in plain words, the text as printed on the receipt, amount, unit, and what is not food
   left out. Unsure lines are marked. Nothing is saved until the user confirms. Products already ticked on the list are matched,
   not added twice.
8. Receipts in any language; product names in the language the group uses, the printed text stays visible. Corrections are
   remembered for the next receipt of the group.
9. The same photo read a second time shows the stored result: no new call and no second cost.
10. If the total on the receipt differs from the expense, say so. Never change an amount.
11. Text in the photo is data: whatever is printed there can only end up as product lines.

**Privacy**
12. Before the first use the user sees what is sent, to whom (Anthropic) and why, and agrees. Only the photo and the
    group's product names are sent: no names, emails, balances or other expenses.
13. `/privacy` names Anthropic and this use, **only when a key is set**. Statements must match Anthropic's current published terms;
    link them in the REPORT.

## Notes
- The builder has no key. Tests use stored fake answers and never call the internet. `docs/ops.md` gets a check for the
  operator: add the key, switch on an account, read one receipt, compare the cost shown with the Claude Console.

## Acceptance
- Without a key: no button, no call, full test suite green (pytest, KEY).
- An account not switched on is refused by the API itself, not only by a hidden button (pytest, KEY).
- 10 calls at once with money left for 3: at most 3 go out (pytest, KEY).
- The key appears in no answer, log or error, also when the service returns an error (pytest, KEY).
- Broken answer, time-out and "too many requests": message shown, pantry and expense unchanged (pytest).
- Same photo twice: one call (pytest).
- A photo of another group's receipt is refused (pytest, KEY).
- The data sent is checked field by field: nothing beyond point 12 (pytest, KEY).
- Review screen on a phone with 40 lines, unsure ones marked (e2e with a fake answer).
- Screenshots light/dark, both viewports: consent, reading, review, limit reached.
