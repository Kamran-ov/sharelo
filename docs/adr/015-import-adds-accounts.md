# ADR 015 — A Splitwise import may add another person's account to a group

Status: accepted (ticket 050). Plan: `docs/specs/050.md`.

## Context

Until 050 a profile entered a group only with its own session: by creating it, joining with
the share link (006) or claiming a placeholder (017). Importing 29 Splitwise groups made every
partner claim a name 29 times.

## Decision

1. During a Splitwise import (API 046 or CSV 035), the importer may match a Splitwise person to
   an existing account, `{"profile": <id>}`. The import adds a member with that profile — the
   member a join would create (`groups.add_profile_member`), with 006's link rule, so the group
   joins that person's Home unless they switch the link off.
2. Only an account the importer already shares at least one group with may be chosen
   (`groups.shareable_profiles`). That is the whole privacy rule: the person already sees the
   importer's name and shares money with them. A stranger's id and a non-existent id get the
   same 400 `profile_not_shared`, so the answer never tells whether an account exists; emails
   are never shown, only the display name and one shared group's name.
3. A remembered match never becomes a member by itself: the page pre-selects it and marks it
   "remembered", the person still presses Preview and Import. Without a memory, an account is
   never pre-selected from a name.
4. Matches are remembered in `importers.SplitwisePersonMap`, per importing profile. It is a
   preference, not a ledger row, so it is overwritten in place and has no `deleted_at`: nothing
   about money depends on it. It goes away only with an account delete (ADR 012): CASCADE on
   both the owner and the matched profile.

## Consequences

- A person can find a group in their list that they did not join themselves. They can switch
  its Home link off (006); leaving a group does not exist for anyone yet.
- Claiming a placeholder *for* someone else is still not possible: that stays the person's own
  claim by link (017).
