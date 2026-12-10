# ADR 018 — Household categories

Status: accepted (ticket 058). Plan: `docs/specs/058.md`.

## Context

Until 058 there was one global category tree, the Splitwise one, seeded by migration and
the same for everyone. People need their own categories ("Pets › Vet") and want to fold the
imported Splitwise ones into them, without one household's names showing up for another.

## Decision

1. **A custom category belongs to a household = a main group** (`Category.owner → Group`).
   Everyone whose `Profile.main_group` is that group sees and edits the same set. Not per
   profile: two partners file into the same main group, Home Insights adds both their shares and
   budgets live on the main group (029), so a per-person category would appear in the shared
   lists under a name one partner cannot pick. Not per group: every trip would need its own
   "Pets" and Home Insights would show one line per copy.
2. **Visibility has one rule**, `ledger/services/categories.py:visible_q(household)`: default
   rows (`is_default`) for everyone, own rows for their household. Guests and profiles without a
   main group see the defaults only and cannot create categories (`no_main_group`).
3. **One write check**, `categories.require_usable(household, category, keep=)`: every API
   write that takes a category refuses another household's (`category_not_available`), except
   an edit that leaves the row's current category as it is (a friend editing Kamran's trip
   expense filed under Kamran's "Vet"). A guard walks the OpenAPI schema so a new write route
   cannot skip it (`tests/test_category_write_routes.py`).
4. **Archive is not a refusal.** An own category is archived (`archived_at`), a default one is
   hidden for the household (`CategoryPreference`). Both leave every picker but stay valid on
   writes: recurring rules, shop rules and learned shops that already point at one keep working,
   and old rows keep their label (the tree sends them flagged).
5. **Merge moves rows only inside the household's own Home groups**: the main group plus every
   actively linked group, minus any group with a member whose profile belongs to another
   household (a profile with no main group counts as another household; guests do not). A merge
   therefore never re-files a row in another household's view; the dialog names the groups left
   out and says their rows stay on the archived/hidden source. Only the expense ids locked and
   counted under the household row lock move (`expected_expenses` must match, else 409
   `merge_preview_stale`). Every FK to `Category` has a written merge decision
   (`categories.MERGE_POLICY`, guarded).
6. **Name mapping reads the shipped tree only.** Splitwise API/CSV imports and the bank fallback
   look names up among defaults, so a household's "Groceries" never catches another household's
   import.
7. **Account deletion orphans, never deletes, a household's categories** (`owner` SET_NULL):
   rows in groups that survive the purge may still be filed under them. An orphan is visible to
   nobody and keeps labelling those rows. This is consistent with ADR 012.

## Consequences

- Changing one's main group (051) changes the categories one sees; the old main group keeps its
  categories (assumed in plan review; moving them is a later ticket if wanted).
- In a trip shared with another household each person picks from their own set; every row still
  shows its label (`GET categories/?group=` adds the other household's ones, flagged `foreign`).
- Default categories still change only by migration (guard in `tests/test_bug_class_guards.py`).
