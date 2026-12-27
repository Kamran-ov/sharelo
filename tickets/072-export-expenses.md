---
id: 072
title: Export what I see to CSV and Excel
status: in-review
risk: low
depends_on: [071]
pr: 114
---

## Goal
Take the data out for own analysis, or to give someone the list of a trip.

## Scope
1. **Export** button on Expenses (group and search results), phone and desktop: exactly the rows and order of the
   current filters. CSV or XLSX.
2. Columns: date, description, category level 1 and 2, amount and currency, original amount and currency, rate, paid
   by, split type, one column per member with their share, notes, source.
3. XLSX: real dates and numbers, header row fixed, a second sheet with totals per category and per person. CSV: UTF-8
   that opens correctly in Excel, choice of comma or semicolon.
4. Settlements on their own sheet (XLSX) or as rows with type "payment" (CSV, optional, off by default).
5. Compare people and Year in review: "Export table" for the numbers shown.
6. Text cells that a spreadsheet would run as a formula are made safe, using the function from 067.

## Acceptance
- Rows and total in the file equal the filtered list on screen (e2e, KEY).
- Member share columns add up to the amount on every row (pytest).
- A description starting with `=` is text in Excel and unchanged for the reader (pytest).
- 10,000 rows export without a timeout; the REPORT gives time and memory.
