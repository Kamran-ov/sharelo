# ADR 012 — Account deletion: hard delete of the user and of solo groups

Status: accepted (ticket 043).

## Context

A person must be able to delete their account (needed before the open-source listing) without
changing anyone else's balances. The ledger's rule is "soft delete only": imports must be
re-runnable, so `Expense`, `Settlement`, rules, shop rules and the rest are never hard-deleted.
A person's data lives in two kinds of place: groups shared with others (where their member row
carries payers, splits and settlements other people's balances depend on) and solo groups
(036: exactly one member — a personal tracker nobody else can see).

## Decision

- **The `auth.User` row is hard-deleted**, not anonymised. It cascades to `Profile`, the
  person's `GroupLink`s, `PushSubscription`s and `NotificationSent` claims; `Budget.created_by`
  becomes NULL, and personal budgets (`Budget.owner`, 071) are deleted. The old credentials stop working and the address can register again as a new,
  empty account. An anonymised user row would be a dead row kept for nothing.
- **Members in shared groups stay.** Before the user is deleted, one `UPDATE` sets
  `profile = NULL` and `guest_claimed_at = COALESCE(guest_claimed_at, now())` on every member of
  the person: the name, payers, splits and settlements are untouched, so every net balance is
  unchanged, and the member is a guest nobody can claim from the share link (the 017 rule, made
  explicit instead of relying on migration 0009's data; amended by ADR 032: once a member has
  *ended* that name, it can be given back and claimed). Consequence under FACTS: their shares
  are guest shares, so the partner's Home analytics and budget status drop them.
- **Solo groups are hard-deleted with all their rows** (`ledger/services/groups.py:purge_group`,
  FK order in `purge_order()`, a test fails when a new model pointing at a group or member is
  not handled). This is the one exception to "soft delete only": the person asked for erasure,
  the rows belong to nobody else, and the group itself ceases to exist, so there is nothing to
  re-import into. The confirm screen names each solo group and its expense count, and the delete
  is refused (`delete_preview_stale`) unless the request carries exactly the solo set the server
  computes inside the transaction.
- **Importer rows of the person in shared groups:** pending bank rows they uploaded become
  `skipped` (a statement is uploader-only, so nobody could decide them any more; never deleted);
  decided rows, shop rules and merchant memories stay — they are group tools. Bank formats are
  the person's own since 060 (ADR 019) and go with the account (`owner` CASCADE); their pks are
  never reused, so ids already staged with them stay unique.
- **What points at a person** is pinned by `test_every_fk_to_user_or_profile_has_a_decided_delete_policy`:
  a new FK to `User` or `Profile` fails it until its outcome is decided here.

## Consequences

- A shared group whose only profile was the deleted person stays, reachable only by claiming
  one of its placeholders through the link; deleting shared groups is out of scope.
- Recurring rules the person paid keep generating in shared groups (payer = the guest member);
  the remaining members can pause or delete them.
- `CLAUDE.md` FACTS "Soft delete only" names this exception.
- **Receipts (070).** Receipts of a purged solo group lose their expense (`SET_NULL`), so nobody can open them, and the next daily job
  erases file and row without the usual 30 days. They leave the server's backups with the last backup that names them, 14 days
  later. Receipts in shared groups stay, as the expenses do.
- **Copies off the server (079).** With `BACKUP_REMOTE`, dumps with the deleted account stay there until the lifecycle rule of the
  bucket removes them, 90 days with our guide. The privacy page says so (ticket 084).
- **The days are checked (084, ADR 039).** Four things kept data longer than 14 and 90 days: the pre-deploy dump, databases set aside by a
  rollback, old dumps while backups fail, and erased receipts whose removal at the remote failed once. `backup.sh` handles the first and the
  last, `watch_backups` reports the others.
- **A second way to delete an account (084):** the clean-up of accounts nobody confirmed or used. It goes through the same `delete_account`.
