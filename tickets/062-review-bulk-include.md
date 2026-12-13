---
id: 062
title: Bank review — include/exclude all rows at once
status: in-review
risk: low
track: light
depends_on: [061]
pr: 96
---

## Goal
In bank import review (021/053/060) there is no way to untick Include on many rows at once. To import
only 2-3 rows the user unticks every other row one by one. Skip is not wanted: excluded rows must stay
in "To review" for later.

## Scope
1. Include column header gets a checkbox (checked / unchecked / mixed) that sets Include on all rows
   currently shown (respects the active tab and filters). It never changes Split/Skip.
2. Bulk bar (rows ticked in the select column): add "Include" and "Exclude (keep for later)".
3. The select column gets a header label "Select" (desktop) so it is not confused with Include.
4. Phone: the same two actions in the review page menu ("Include all shown", "Exclude all shown").
5. Skipped rows are not affected by any of these.

## Acceptance
- Header checkbox unticks all shown rows; Import button shows 0; tick 2 rows → "Import 2" imports
  exactly those 2; the rest stay in To review, none in Skipped (e2e, KEY: fails if excluded rows
  end up Skipped).
- With a filter active, only filtered rows change (vitest).
- Bulk Include/Exclude on selected rows (vitest); phone menu actions (e2e at 390x844).
