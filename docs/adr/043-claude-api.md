# ADR 043 — Claude reads receipts: money, privacy, and once

Status: accepted (ticket 095). It builds on ADR 041 and 042. Ticket 096 uses the same connection.

## Money

- **The highest possible cost is counted before the call, the real one after it.** `ai/spending.py:reserve` adds the month's costs and the highest cost of this call behind one advisory lock for the whole server. Counting only afterwards, ten calls at the same moment would all see "enough left". The highest cost is a real bound: at most 4,784 tokens
  per picture, one token per byte of text, 4,000 for what the API adds, and the whole of `max_tokens`.
- **Nobody knows what a call cost when it did not end.** So a time-out, a lost connection, a 500 and a restarted server keep the highest cost. Only an answer that Claude gives before its model runs (400, 401, 403, 404, 413, 429, 529) costs nothing.
- **A call that never ended stops counting as running after 120 seconds** (`RUNNING_ENDS`), and the next `reserve` marks it. Otherwise three restarts in the middle of calls would switch the feature off until somebody edits the database.
- **Each try is a row, and the SDK's own retries are off.** They would hide a call that may have cost money. One retry, only soon after the start, never after a time-out.
- **Whole nano-dollars** (a billionth of a dollar). One token of Haiku costs 100, so cents would need rounding. This is the operator's bill and not money of a group; CLAUDE.md §2 names it as the exception.
- **The month is the one in UTC**, as in the Claude Console, so that the page and the bill can be compared. The day for the number per account is the server's.
- **Nobody is exempt**, not "no limits", not the operator. ADR 039's limits protect a disk and may be a little wrong; these protect money and the app's eight threads (at most 3 calls at once).
- **A model without a price in `ai/prices.py` does not start the app.** Opus is left out on purpose: its data is kept and can be reviewed at Anthropic under other rules ("Covered Models"), which the privacy page does not say.

## Privacy

- **Two switches: the operator's for an account, and the person's own agreement.** Both are checked by the route, not only by the button. Without a key there is no button, and the privacy page does not mention Anthropic.
- **What is sent is one list in one place** (`pantry/services/receipt_reading.py`): the instruction, the schema, the photo without its hidden data, and up to 200 product names of the group. A test compares the whole request with it, so a new field fails.
- **An agreement is a row that is never changed but for the time it was taken back.** It has to show that and when somebody agreed. The text has a version; a new one asks everybody again.
- **The key leaves the program only in the request.** No exception of the SDK leaves `ai/client.py`, and none is logged: Claude repeats in an error what it was sent. The address is written out, so no variable of the machine can send photos elsewhere.
- **Never import `anthropic` at the top of a file.** `client._sdk` loads it when it is needed, and sets the levels of its loggers again afterwards: loading it with `ANTHROPIC_LOG=debug` turns them up, whatever `LOGGING` says.
- **Anthropic's pages give two answers about storage** ("not by default" and "within 30 days"). We say the longer one.

## What is deleted for good

Two more exceptions to "soft delete only" (CLAUDE.md §2):

- rows of `AiCall` after 400 days: a record of costs with an account on it, not of the ledger;
- the lines and the total in a `ReceiptReading` after 30 days: a copy of a receipt that nobody asked to keep. The row stays.

## Once

- **The same photo is read once per group.** "The same" means the same bytes after `clean_photo`. A photo stored with an expense and the same file chosen in the pantry are therefore one. A second photo of the same paper, or the same file from another browser, is another photo: a second call, and its products are shown as "Already at home" and not ticked.
- **A receipt comes home once.** Confirming is one change in the log of ADR 041, and its id is the id of the reading. So the log that already stops a repeated change stops the second tap, the second phone and the same photo next week. The kind `receipt` is made by the server only; a device cannot send it, and it never waits in a queue.
- **Products that came home in the last 3 days are not ticked.** The usual order is "Finish shopping", then the expense, then its photo. The ticked products are at home by then.

## What Claude says is a proposal

- **Nothing is written before a person presses "Add".** Reading writes only its own row.
- **Every value is checked again.** The schema promises a form, not sense. Amounts are text that the server reads and multiplies with whole numbers; what cannot be right is left out and the line marked.
- **Text in the photo can only become product lines.** Claude gets no tools, unknown fields are ignored, and nothing in `receipt_reading.py` can write an expense. A total that differs is said and never put right.
- **Long receipts are cut into parts by us.** Claude makes a picture smaller when a side is over 2,576 px, and a till receipt of 1000 × 5000 would be 515 px wide.

## Addendum (ticket 096)

- **The consent has version 2** and names receipts and meals. One agreement for both, so everybody was asked again.
- `client.ask` takes `max_tokens`, `effort` and the sentence for an answer that is of no use. Receipts keep what they had. The texts of the limits speak of Claude, because both count together.
- Meals use Sonnet: about $0.09 is reserved for a call.

## Known limits

- How well real receipts are read was not measured: the build had no key. `docs/ops.md` has the first check.
- Reading holds one of the eight threads for up to 90 seconds.
- A line that stands in two parts of a long photo may come twice; the second is marked "Please check".
- PDFs are not read.

## Rejected

- *A limit only in the Claude Console:* it works, and is the second wall (`docs/ops.md`), but everybody would get an error without a reason, and no account could be held back.
- *Counting tokens first with the API:* sends the photo twice, and the count is an estimate.
- *Confirming through the queue of the device (ADR 041):* it would need a prediction on the device for something that was read online a minute ago.
- *Asking for the group's language:* the product names show it, and they are sent anyway.
