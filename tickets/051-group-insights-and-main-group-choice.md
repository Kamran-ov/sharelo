---
id: 051
title: Insights inside every group; each account chooses its main group in Settings
status: done
risk: normal
depends_on: [050]
pr: 74
---

## Goal
Every group has its own Insights (a trip: "where did our money go on this trip?"), and Home
Insights stays the combined view. Each person picks their own main group in Settings, and
someone who joins a group without having a main group is offered to make it theirs. No console
work for the operator.

Found in production (2026-12-05): the partner created their account through the Home share link and
claimed their name, but Insights showed nothing for them — joining does not set a main group
(006), and Insights only shows the viewer's main group.

## Scope
1. Group Insights
   - Inside any group: the bottom-nav "Insights" tab opens Insights for **that group** (API from
     022: `groups/{id}/analytics`, compare, projection as in 027). Title shows the group name.
   - Cards in a group view: hero total, Where it went (level 1 → level 2 drill-down), last 6
     months / month by month, biggest changes, fixed vs flexible. Not shown: Year over year
     across years when the group spans < 13 months, Trips this year (Home only). Add a
     **"By day"** card for groups whose expenses span ≤ 60 days (trips): total per day, tallest
     days, average per day.
   - Optional per-member split card in a group view ("who spent on what" — our shares per
     member), collapsed by default; Home view keeps no per-person card.
   - Scope switch at the top of Insights: **This group | Home** (Home only when the viewer has
     a main group and the group is linked to it or is it). Remembered per device.
   - Guests: may see a group's Insights (as allowed by 022), never Home.
   - Solo groups (036) use "My spending" wording.
2. Main group choice
   - Settings → Account → **"Main group (Home)"**: dropdown of the viewer's groups; changing it
     moves the viewer's active GroupLinks from the old main group to the new one (other members
     are not affected); confirm sheet explains this in one sentence.
   - When a profile with no main group joins or claims a member in a group (link, guest→account,
     import 050), show a one-time prompt "Make <group> your main group (Home)?" with Yes / Not
     now. Yes sets it and links the person's other groups to it (006 rules).
   - Insights without a main group shows "Choose your main group to see Home Insights" with a
     button to the setting, instead of an empty page.
3. Splitwise import preview: for a non-group currency whose balance differs between Splitwise and
   the import (seen: Home group, BGN 0.00 vs −6.20, EUR equal), list the rows that make up the
   difference (e.g. Splitwise currency-conversion entries) so the user can see why.

## Acceptance
- Trip group: Insights shows that group's totals; numbers equal `groups/{id}/analytics`; the
  "By day" card appears for a 5-day trip and not for Home (KEY pair on the ≤ 60-day rule).
- Switching scope to Home shows the Home numbers; a guest sees no Home option.
- The partner case: a profile that joined Home by link with no main group sees the prompt; after Yes,
  Home Insights work for them (e2e).
- Changing main group moves only the viewer's links; another member's links unchanged (test).
- BGN difference explained by listed rows in the preview (fixture with a conversion entry).
- e2e screenshots (light/dark): trip group Insights with By day; scope switch; main group
  setting; join prompt.
