# ADR 032 — After a person's access ended: new splits, rules, undo, leaving

Status: accepted (ticket 076; rules and open balances decided by Kamran, 2026-12-28). Replaces "What goes on" of ADR 025 and amends ADR 012 for ended names.

## New splits leave them out

- `ledger/services/sharing.py` is the one place that says between whom something new is split: every member whose access was not ended. `frontend/src/lib/sharing.ts` is its twin.
- **Editing** a stored expense uses those and everybody already in it. Otherwise a new amount would move money from the person who left to the others.
- A **typed** expense may still name them on purpose (payer, exact amounts, shares): the last electricity bill arrives late. A bank row, a rule and a shop rule may not.
- A **stored** split that names them (shop rule, learned shop, category default) is kept but not used, so an undo brings it back (one exception, next point). The bank review keeps its category, offers another split, and takes the row out of
  "Accept all suggestions": a split nobody chose is never imported in bulk. This holds for every replaced split.
- **Exception: a learned shop that was used meanwhile.** It holds the newest decision for the shop (030). Importing a row of that shop with another split is such a decision and replaces the stored one, and undo does not bring the old one
  back. Holding on to it would mean ignoring what the person just chose, on every row until an undo that may never come. A shop **rule** was saved on purpose and changes only when somebody edits it, so it does come back.
- "All for the other" without a name means somebody else once a person left. Rules always store the name; a shop rule without one is not used.
- The group is **not** solo when one person is left. `is_solo` counts every name, so Balances stays and the old debt can be settled.

## Rules that need them are paused

A rule needs a person who pays it or whom its split names. An equal split names nobody and goes on between the others. `RecurringRule.paused_for` says that the app paused it and because of whom. The others are told by a
card in every tab until somebody decides, and by push. The daily job checks again before it creates an expense, so rules from before 076 needed no data migration.
Undo does not resume a rule: somebody may have entered the bill again meanwhile.

## Undo goes through the share link

- The name becomes unclaimed, like one added with "Add person". The account is not remembered when access ends, and nobody is put back into a group they left themselves.
- **Any member with an account may do it.** ADR 025 lets only somebody who joined earlier *end* an access. That cannot hold for undo: when the first member leaves, nobody joined earlier. A newcomer gains nothing, because they see
  the share link and can let anybody in.
- A guest's browser holds the member id, so undo takes the id out of every stored session. A lost phone does not come back with the name.
- **Deleted accounts (amends ADR 012).** ADR 012 leaves a name nobody can claim, so that a stranger with the link cannot take it. Once somebody has ended that name, the data does not say whether it was an account or a guest, so
  undo cannot refuse it. The name is still never offered by itself: a member with an account must end it and then give it back, and the question names the risk.

## Leaving

- The same as ending one's own access, for guests too. An open balance needs a yes; it is read under the group's lock.
- The last person with an account cannot leave: nobody could manage the group, or open it at all.
- The share link stays: the person goes by choice, and invitations already sent should keep working.
