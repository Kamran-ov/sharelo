---
id: 050
title: Splitwise import — map people to existing accounts, remember mappings across groups
status: done
risk: normal
depends_on: [049]
pr: 73
---

## Goal
Importing 29 Splitwise groups is quick: a Splitwise person who already has a Sharelo account
(e.g. a partner) is added to each imported group with their own account, so they never have to
claim a name 29 times; and once a Splitwise person is matched, every next group in the same
session is pre-matched.

## Scope
- Match-people step (046 API and 035 CSV): the options for each Splitwise person become
  1. a member already in the target group,
  2. **an existing Sharelo account** among people the importing user already shares at least
     one group with (shown by display name; email never shown), → creates a Member linked to
     that profile in the target group (GroupLink rules from 006 apply to that profile),
  3. add as a new person (placeholder, 017),
  4. (API only) "this is me" pre-selected for the key owner.
- Remembered mappings: `SplitwisePersonMap(importing_profile, splitwise_user_id → profile or
  "placeholder name")` saved when a group is imported; next groups in the session (and later
  sessions) pre-select from it, editable. CSV route: map by Splitwise display name.
- Privacy: only profiles the importer already shares a group with can be chosen; a test proves
  a stranger's profile is not offered and cannot be submitted.
- The imported group appears in the linked person's group list immediately; their Home rollup
  follows 006/008 rules (link created for them as for a normal join).

## Acceptance
- A partner is already in Home; importing a second group maps their Splitwise id to their account → they are
  a member with their profile, no placeholder, the group shows in their list (KEY: a placeholder is
  created instead when the option is removed — pair).
- Third group pre-selects both people from the remembered map.
- Choosing a profile not sharing any group → 400 and nothing written.
- e2e (local): two consecutive group imports, second pre-matched.
