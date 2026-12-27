---
id: 070
title: Receipt photos on an expense
status: in-review
risk: normal
depends_on: [069]
pr: 110
---

## Goal
Keep the receipt with the expense. Attach only: reading the text of a receipt is not part of this ticket, but the
stored photo must be good enough to do that later.

## Scope
1. Add up to 5 photos or PDFs to an expense, when adding or later. Phone: camera or gallery. Desktop: file button,
   drag-and-drop and paste.
2. Photos are made smaller in the browser before upload (longest side about 2000 px, text still readable), turned the
   right way up, and location data is removed. The server removes location data again, whatever the browser did.
3. Limits: 10 MB per file; types checked by content, not by name; total storage per group shown in group settings.
4. **Private**: a file is only served after the same access check as its expense. No guessable or public address.
5. View: small preview on the expense, full screen with zoom, download. A paperclip marks expenses with a receipt in
   the list, with a filter "Has receipt".
6. Deleting an expense hides its files; they are erased after 30 days by the daily job. Restoring brings them back.
7. **Backups**: files are included in the backup, the restore check and the server move (068), and in the account
   export (043). REPORT: expected storage per 1,000 receipts.

## Acceptance
- Outsider, former member and signed-out visitor cannot open a file, even with its full address (pytest, KEY).
- A photo with GPS data has none after upload, also when sent directly to the API (pytest, KEY).
- A text file renamed to .jpg and an SVG with a script are refused (pytest).
- The 068 check reports a missing file (test).
- Photo taken sideways is shown upright (e2e).
- Screenshots light/dark, both viewports.
