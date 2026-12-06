# ADR 016 — Changing a person's main group

Status: accepted (ticket 051). Plan: `docs/specs/051.md` §2.

## Context

Until 051 `Profile.main_group` was set only when a group was created or joined `as_main`
(006). A person who joined their partner's Home by link, claimed a placeholder (017) or was
added by an import (050) had no main group, so no Home, and nothing could change a main group
afterwards. Links (`GroupLink(profile, sub_group, main_group, active)`) say which of a person's
groups feed which Home.

## Decision

1. `groups.set_main_group(profile, group)` (API `POST groups/{id}/make-main`) changes only the
   caller's own `main_group` and the caller's own links. A partner who shares the old main group
   keeps it, and keeps every link of theirs byte for byte.
2. **First main group:** every other group the person has a member in is linked to it (the 006
   rule, `_auto_link`).
3. **Links move with the person, all of them, each keeping its `active` flag.** The ticket said
   "active GroupLinks"; we widen it to every link. Moving only the active ones would leave an
   inactive link pointing at a group that is no longer this person's Home, and switching it on
   later would feed the wrong Home with no error.
4. **The turned-around link.** The link whose sub-group is the new main group (if any) is turned
   around in place: `sub_group` = the old main group, `main_group` = the new one, `active` =
   true (the old Home was wholly in Home; the person can unlink it afterwards). Without such a
   link, `_auto_link` creates one from the old main group. No row is deleted, and no link of a
   person ever has `sub_group` equal to that person's main group.
5. **Budgets stay with the group** (029). After a change the person sees the new main group's
   budgets; nothing is copied or moved.
6. **One profile-row lock for every link write.** `_auto_link`, `_adopt_main`,
   `set_link_active` and `set_main_group` first take `SELECT … FOR UPDATE` on the person's
   `accounts_profile` row (`groups._locked_profile`) and read `main_group_id` from that locked
   row, never from the caller's instance. They refuse to run outside a transaction, so the lock
   is held until commit. A join, claim, guest adoption or import that commits after a change
   links to the NEW main group; one that commits before is moved by the change.
7. **Home reads check the person's current main group.** `home._links` counts a link only when
   its profile's `main_group` is that Home, so a link left stale by any future path can never
   feed a group that is no longer that person's Home.

## Consequences

- Making a trip the main group turns the old Home into a linked sub-group of it: its spending
  keeps appearing in the person's Home, as before, from the other side.
- Two tabs changing the main group at once are serialised by the lock; the second sees the
  first's choice as the old main group.
