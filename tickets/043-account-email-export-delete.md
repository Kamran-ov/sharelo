---
id: 043
title: Account — change email, change password, export my data, delete my account
status: in-review
risk: risky
depends_on: [036]
pr: 57
---

## Goal
Each person controls their own account: change email safely, change password while signed in,
download their data, and delete their account without breaking anyone's balances. Needed
before the open-source listing. Source: `docs/tabloto-review.md` Top 10 #10.

## Scope
- Change email: Settings → enter new email + current password → link sent to the NEW address
  (reuse 028's signed links, 1 hour); clicking applies the change; the OLD address gets a
  notice. Google-only accounts: not available (message explains).
- Change password (signed in): current + new twice; other sessions logged out. Add if missing.
- Export: Settings → "Download my data" → JSON (profile, groups I'm in with members' display
  names only, all expenses/settlements/recurring rules/budgets of those groups that involve me)
  generated on request, streamed as a file. No other people's emails.
- Delete account: confirm by typing "delete" + password (or Google re-auth). The profile and
  user are removed or anonymised; every Member that pointed to it becomes an unclaimable guest
  member with the same display name (ticket 017 rule), so all balances and history stay
  exactly as they were. Push subscriptions, sessions and pending tokens are deleted.
- Sole-member groups (036) of a deleted user are deleted with their data after the confirm
  shows how many.

## Acceptance
- Email change: link to new address applies it; old address notified; reused/expired link →
  400 (KEY pair with the success case).
- Delete account: balances of every group before == after (assert per member); the member is
  no longer claimable from the join page; login with the old credentials fails.
- Export contains only groups the user belongs to and no other user's email.
- e2e (local, screenshots): change email flow with captured mail; delete account confirm.
