---
id: 064
title: Bank review and formats — keep my edits, always skip, skip by column value, say what is missing
status: in-review
risk: normal
depends_on: [063]
pr: 100
---

## Goal
Problems found while importing real Wise and Revolut files (2026-12-12/13). Phone and desktop.

## Scope
1. **Edits survive**: description, category, split, Include and Remember of rows not imported yet are saved as
   a draft per row, on the server. Leaving the page or changing device loses nothing. Replace the text "leaving
   the page loses them". Autosave with a small "Saved" state; a failed save is shown, not hidden.
2. **Always skip this shop**: on a row with Split = Skip, Remember becomes available and means "always skip this
   shop". Next import these rows arrive already in Skipped with the reason "Always skipped". The list of always
   skipped shops can be seen and undone where the remembered shops are managed.
3. **Own transfers**: in Account, a list "My own names and accounts" (e.g. my name as banks write it). Rows whose
   shop matches one of them are suggested as Skip, "Transfer between my own accounts". A suggestion only: the
   user can change it. Match on the normalised whole name, not on a part of it.
4. **Skip rows by column value** in a bank format: choose any column and tick the values to skip (values from the
   sample shown as chips). Example: Revolut `Tipo` = currency exchange. More than one such rule is allowed. Skipped
   rows are counted with the reason. A value never seen in the sample is **kept** and marked "new value" in review,
   so nothing disappears silently.
5. **Save explains itself**: a disabled Save in the format page lists what is missing next to the button, and
   clicking an item jumps to that field.
6. **Remember conflict**: when a ticked Remember would change what is saved for that shop, the row says
   "Will change the saved rule: Shared -> Personal". Rows of one import that disagree about the same shop are
   pointed out before Import, and the user chooses which one is kept.

## Acceptance
- Edit 3 rows, reload, open in a second browser session: edits are there (e2e, KEY: fails without the draft).
- Drafts are private to the person who imported the file (pytest).
- Import writes exactly what is shown, and drafts of imported rows are gone afterwards (pytest).
- Always skip: second import has the row in Skipped with the reason; undo brings it back next time (pytest).
- Own name rule: "Kamran H" does not match a shop "Kamran Hotel" (pytest).
- Column rule: listed values skipped and counted; an unknown value reaches review (pytest, KEY).
- Two disagreeing Remember rows for one shop are reported before Import (vitest).
- Screenshots light/dark, both viewports.
