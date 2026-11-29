# ADR 007 — Solo groups are computed; amount edits re-derive on the only member

Status: accepted (ticket 036)

## Solo is the member count

**Decision.** A group is *solo* when it has exactly one member (placeholders and guests count).
`ledger/services/groups.py:is_solo` / `solo_member` compute it; nothing stores it, and there is
no migration.

**Consequences.**
- Every group is solo from creation until a second member joins or is added. Before 036 a fresh
  group's expenses were already 100 % on the creator, so balances are the same either way; only
  the stored label of those first expenses is `personal` instead of `equal`.
- Existing one-member groups switched to the solo UI on deploy. **Nothing is rewritten**: their
  expenses keep their stored `split_type` until an amount edit (below).
- Members are never removed, so a group never goes back to solo. When a second member arrives,
  past expenses stay `personal` (they were that person's spending) and new expenses use the
  normal presets.

## Amount edits in a solo group

**Decision.** In a solo group, any edit that changes an expense's amount (an `amount_cents`, a
new original amount, or a date change that re-converts a foreign expense) writes **one payer row
and one split row on the only member, both = the new amount**, and sets `split_type="personal"`,
whatever the stored type. Edits that do not change the amount leave the stored type alone.
Code: `ledger/services/expenses.py:update_expense(solo_member=…)`.

**Why.** A solo group holds non-personal rows: expenses of groups that had one member before 036
(default split `equal`), Splitwise API imports, rows from before a placeholder was added. The
012 PATCH rule re-derives only split types that need no params, and the solo API refuses every
split key, so an `exact`/`shares` row could not be edited and an `equal` one would rely on
reproduction. The only member already carried 100 %, so making it `personal` keeps payers and
splits summing to the total (HARD RULE 3) and changes no balance or analytics figure.

## Recurring rules

**Decision.** A rule created in a solo group is `personal` on the only member and **stays
personal** after the group becomes shared (it is that person's subscription); the user edits the
rule to share it. Plan 036 open question 1, accepted as assumed.
