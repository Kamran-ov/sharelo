---
id: 065
title: Year in review
status: in-review
risk: normal
depends_on: [064]
pr: 101
---

## Goal
A page that tells the story of one year in a minute, ready for the end of December and useful for any past year
(the Splitwise history goes back to 2023). Phone and desktop, each with its own layout.

## Scope
1. Insights -> **Year in review**, with a year picker of the years that have data. For Home and for any group whose
   expenses span more than 60 days. For the running year it says "so far" and until which date.
2. Sections, each with one short sentence built from the numbers plus a chart or list:
   - Total of the year, average per month, difference with the year before.
   - Month by month, with the highest and lowest month named.
   - Where it went: top categories, and the three that grew and shrank most against the year before.
   - Per person: Spent, Shared, Personal (063).
   - Trips of the year: total, days, per day; the most expensive one.
   - Top shops, by money and by number of visits.
   - Subscriptions and recurring: total for the year.
   - Five biggest single expenses.
3. **No comparison when it would mislead**: if the year before starts later than January, or a section has no data,
   say so or leave the section out. Never show "+100%" against an empty year.
4. **Share**: save as an image or print to PDF. Before sharing, a choice to hide amounts and show only percentages.
   No public link.
5. All numbers come from the existing analytics services; no second calculation of a total.

## Acceptance
- Every number equals Insights for the same year, group and person (pytest + e2e, KEY).
- Year before incomplete -> no percentage, a sentence instead (pytest).
- "Hide amounts" leaves no amount anywhere in the exported image/PDF, labels and tooltips included (e2e, KEY).
- The page loads in under 2 s with 5,000 expenses in the test data; the REPORT gives the measured time.
- Screenshots light/dark, both viewports: full year, running year, first year without a year before, hidden amounts.
