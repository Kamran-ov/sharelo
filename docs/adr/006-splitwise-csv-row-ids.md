# ADR 006 — Splitwise CSV row ids are frozen; payments go from the positive person

Status: accepted (ticket 035)

## Row ids

**Decision.** A row imported from a Splitwise CSV export has `source="splitwise"` and
`external_id = "swcsv:<CUR>:" + sha256(...)`. `<CUR>` is the row's Splitwise currency. The hash
covers these seven values, joined by `\x1f`:

1. our **target group id**;
2. the row's date, ISO;
3. the description, stripped, with whitespace runs collapsed (**empty for payments**);
4. the cost in integer cents;
5. the row's currency;
6. the person columns as **mapped member ids**: `"<member_id>=<cents>"` for each non-zero net,
   sorted by member id and joined by `;`;
7. `dup_index`: the number of earlier rows in this file with the same values 1–6.

Code: `importers/splitwise/csv_mapper.py:external_id_for` (with `_row_key`, `assign_external_ids`).

**Why.**
- The CSV carries no Splitwise group id, and the file name contains the export date. So our
  group id is the only stable "file id". The same file imported into two of our groups gives two
  independent copies.
- Member ids, not names: renaming someone in Splitwise, adding a person (a new all-zero column)
  or reordering columns gives the same ids. The category is left out, so recategorising in
  Splitwise does not duplicate a row.
- Payments leave the description out. Splitwise writes it from the people's names ("Alex paid
  Sam"), so a rename would re-hash every payment. Found during the build with the
  `home_newer.csv` fixture.
- `dup_index` keeps two identical coffees on the same day as two rows. A newer export with a
  third coffee creates exactly one.
- The currency sits in the readable prefix so the balance check can select one currency's held
  rows for expenses and settlements alike (`Settlement` has no original-currency column).

**Consequences.**
- **Changing the recipe re-imports every CSV row ever imported.** Old ids no longer match, and
  nothing is ever deleted. A change needs its own ticket with a migration plan.
- Because ids use member ids, matching a person to a *different* member than last time re-hashes
  every row they touch. The balance check refuses that upload (`rows_not_in_file`) instead of
  doubling it. The same goes for a row edited or deleted in Splitwise after import: its old
  version is held here but not in the file.
- CSV rows and API rows (019, numeric ids) never share an id. That is why a group that already
  holds an API import refuses a CSV import (`splitwise_api_import_present`): the same history
  would be counted twice.

## Payment direction

**Decision.** A row with Category `Payment` becomes a `Settlement` **from the person whose
column is positive** (the one who paid) **to the person whose column is negative** (the one who
received). Reviewer decision, plan 035 round 1.

**Why.** In Splitwise's export a positive cell means "paid more than their share". In a payment
the payer paid it and the receiver owes it, so the payer's cell is positive. Our `Settlement`
raises `from_member`'s net by the amount, so only this direction reproduces the file's Total
balance row (the KEY test, `test_import_balances_equal_total_balance_row`).

**Do not "fix" this back to the ticket's wording.** Ticket 035 says "Settlement from the
negative person to the positive person". Under the ticket's own sign convention that is
backwards.

## Addendum (ticket 036): one-person files

A Splitwise export with **one** person column has every net at zero. Since 036 each of its
non-payment rows with a cost becomes that person's `personal` expense (before, all were skipped
as `no_effect`). **The recipe above is unchanged**: item 6 lists non-zero nets only, so for these
rows it is the empty string. Test: `tests/test_importers_solo.py::
test_one_person_csv_row_ids_follow_frozen_recipe`. A multi-person file's all-zero rows are still
skipped as `no_effect` (the file does not say whose they are).

## Addendum (ticket 045): rows someone paid for themselves in a multi-person file

A row with a cost whose person cells are all 0.00, in a file with two or more person columns,
is no longer skipped as `no_effect`: it is asked for (a person, or Skip), optionally matched by a
description marker. **The recipe above is unchanged.** Its people part (item 6) is empty, as for
036's one-person files, and its description (item 3) is the description **as written in the
file**, marker included. So its id is the same whoever is chosen, whether a marker matched or the
row was skipped, and a re-upload finds it as `existing` and asks nothing. These rows take part in
the dup-index pass with the other rows, in file order; a key with an empty people part never
equals the key of a row with a non-zero net, so the id of every row imported before 045 is
unchanged. Tests: `tests/test_importers_splitwise_csv_map.py::
test_zero_net_row_id_does_not_depend_on_choice` and
`::test_ids_of_non_zero_rows_unchanged_by_zero_net_rows`. A skipped row is not stored, so a later
upload asks for it again.
