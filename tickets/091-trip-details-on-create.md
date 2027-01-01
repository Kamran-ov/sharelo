---
id: 091
title: Trip dates and budget when creating a group
status: in-review
risk: normal
depends_on: [090]
pr: 150
---

## Goal
Trip mode (081) can only be set in group settings, after the group exists. It belongs on the page where the group is made.

## Scope
1. The create page offers the **same group types as group settings**. The type is the switch: no separate "trip" toggle, so the
   two can never disagree.
2. Choosing **Trip** shows its fields on the same page: start date, end date, budget, and every other trip field that group
   settings has today. All stay optional.
3. Other types show no trip fields. If a type has settings of its own today, they appear in the same way.
4. One shared form part and one set of server checks for both pages, not a copy.
5. Group and details are saved **together**. A wrong value creates no group; the message stands next to the field and
   nothing typed is lost.
6. Changing from Trip to another type before saving does not save the trip values. Changing back shows them again.
7. The budget is in the currency chosen for the new group. The privacy choice of 081 (whole group or only me) is offered too.
8. Group settings keep working as today. If creating a group works offline today, it does so with trip fields too.

## Acceptance
- Trip with dates and budget, and trip without any of them: both are created (pytest, e2e).
- End before start: message at the field and no group in the database (pytest, KEY).
- Trip filled in, then changed to another type: no trip values stored (test, KEY).
- A trip made here and one set up later in settings have identical data and the same Today card (pytest).
- A private budget set here is not visible to another member (pytest, KEY).
- Creating an ordinary group is unchanged (e2e).
- Screenshots light/dark, both viewports: ordinary type, Trip chosen, error shown.
