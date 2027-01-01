---
id: 056
title: Groups list — main group on top, search and filters, group type, collapse settled groups
status: done
risk: normal
depends_on: [055]
pr: 84
---

## Goal
With ~30 groups imported, the groups list (phone list and desktop sidebar + groups overview from
055) is hard to use. Make it easy to find a group and keep old, settled groups out of the way.
Phone and desktop both, each in its own layout (052 rules: phone layout changes only where this
ticket says so).

## Scope
1. **Main group always first**, with its own coloured tag "Main · Home" (new token in
   `tokens.css`, distinct from the grey "linked to Home" tag). Not affected by filters or sort.
2. **Group type**: new field on Group, `kind` = `home` | `trip` | `other` (migration).
   - Default for existing groups: `trip` if its expenses span ≤ 60 days (051 rule), else `other`;
     the main group is `home`. Imports (035/046) set it the same way.
   - Editable in the group's settings (one dropdown).
3. **Search and filters** above the list: name search; type (Home/Trip/Other); year (years the
   group has expenses in); status (Open balance / Settled); "Has my personal expenses". Filters
   combine; "Clear all". Phone: search field + a filter sheet. Desktop: one filter row on the groups
   overview, and a compact search at the top of the sidebar group list.
4. **Sections and collapse** (like Splitwise, but clearer):
   - **Active**: open balance ≠ 0 in any currency, or activity in the last 60 days.
   - **Settled**: everything else, collapsed by default, header shows the count
     ("Settled · 24"), click to expand; expanded/collapsed remembered per device.
   - Per group **Hide** (my view only, stored per profile, not per group): hidden groups appear
     only under "Hidden · n" at the bottom, collapsed. Unhide from there or from group settings.
     A hidden group with a new expense or a non-zero balance comes back to Active by itself.
   - Within a section: sort by last activity (default) or name.
   - Desktop sidebar: same sections, Trips grouped by year inside Settled
     ("Settled › 2025 › …") when there are more than 10 settled groups.
5. API: list endpoint returns `kind`, `first_date`, `last_date`, `years`, `settled` (all
   currencies zero), `has_my_personal`, `hidden_for_me`; filters done client-side unless the
   plan shows a reason. Update docs/api.md and the schema.

## Acceptance
- Main group is first with the new tag regardless of filters/sort (vitest + e2e on both viewports).
- Defaults: a 5-day group gets `trip`, a 2-year group `other`, the main group `home` (pytest,
  KEY: fails if the 60-day rule is changed to < 60).
- Settled section collapsed by default with the right count; a settled group gets an expense →
  moves to Active (pytest for `settled`, e2e for the UI).
- Hide is per person: the partner hiding a group does not hide it for Kamran (pytest).
- Filters: type + year + status combine correctly (vitest).
- Screenshots light/dark, phone 390×844 and desktop 1440×900: list with sections, filter sheet /
  filter row, collapsed and expanded Settled, Hidden section.
