# ADR 025 — Ending a person's access to a group

Status: accepted (ticket 067; decided by Kamran in #105).

- **The name stays, the access ends.** The member loses its profile and gets `access_ended_at`. No expense, payer, split,
  settlement or rule is written, so no balance moves. This is what deleting an account does to a shared group (ADR 012).
- **Why a column:** a guest's session holds the member id, and a claimed member without a profile is exactly what a valid
  guest looks like. `accounts/services/access.py:held_guests` is the one check of session ids; every reader uses it.
- **The share link is replaced in the same transaction**, or the old one would let the person straight back in.
- **Who may:** a member with an account who took their place earlier (`guest_claimed_at`). Groups have no owner. With "any
  member may", a newcomer could put the household out. A stranger who joined second can still end the third person's
  access; whoever joined before the stranger ends theirs, and the third person joins again under a new name.
- **At once:** membership is read on every request, and Home, pushes and the export start from the members that carry a
  profile. If it was the person's main group, they have none until they choose one.
- **What goes on (replaced by ADR 032, ticket 076):** rules that name the person, and their share in new equal splits. Pausing a rule would silently stop the
  rent for everybody else. Draft ticket 076.
- A deleted account's name cannot be told apart from a guest in old data, so "End access" is offered for it too. It then only
  marks the name and replaces the link.
