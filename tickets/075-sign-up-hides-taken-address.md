---
id: 075
title: Sign-up does not say that an address is taken
status: in-review
risk: normal
depends_on: [076]
pr: 125
---

## Goal
Registering tells nobody whether an address already has an account. Today it answers "email taken". That needs a share link or
open sign-up, so it is a small leak (finding 19 in `docs/security-check.md`).

## Scope
- Sign-up answers the same for a new and a taken address, and continues with a click in a mail. The owner of a taken address
  gets the mail that 043 already sends in this case.
- What happens when email is off on the server.

## Out of scope
- Google sign-in, password reset.

## Acceptance
- The same status, body and work for a new and a taken address (pytest).
- A new person reaches the group they were invited to after the click (e2e).

## Notes
One more step for every new person. That is the price, and the reason why this is a draft.

## Operator decision (2026-12-28)
Approved: open sign-up is on and Brevo is set up on the server. If email is off, sign-up keeps working as it does today.
