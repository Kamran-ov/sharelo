# ADR 039 — Open to strangers: limits, who has none, what may be deleted, and a privacy page that is true

Status: accepted (ticket 084).

## Whom a write counts for

- `Group.created_by`, and `counts_for` on `Expense`, `Receipt` and `ImportBatch`, point at the **profile**, not the member. Leaving a group therefore does not set a count back. They are in no answer of the API and say nothing about rights.
- The account that writes. A **guest** has none, so the write counts for the account that made the group; without it, for one without limits, else for the one that has been there longest. Otherwise private windows would be a way around every limit.
- Nobody in the group has an account: the group's own rows without an account are counted.
- Only **typed** expenses count for the day. Rules come from a job. Bank rows and Splitwise rows were counted at the import, so turning them into expenses never uses up the day.
- **Deleted rows count**, because they stay: expenses for ever, receipt files for 30 days. Otherwise adding and deleting in turn would fill the disk.
- Rows of an import count per import **and** per day. Otherwise one account could import the limit a thousand times.

## The limits are not exact under load

Two requests at the same moment can both see "one below", so an account can go over by at most the 8 requests the server handles at once. A lock per account would make a person's own expenses wait for each other. The limits protect a disk, not money.

## At a limit nothing typed is lost

The day's limit is **429**, which the app already treats as "not decided": the expense stays on the device with its reason. The app asks again **once an hour, with one request per group**, and at once when somebody saves the expense again. The other limits are 409: waiting does
not help, somebody has to do something. A repeat with the same `client_id` is answered before any limit.

## Who has no limits

`Profile.no_limits`: `before_084` is written by one migration and never again, and the operator cannot take it away, because it is a promise. `operator` is given on the page and by `create_account`. Superusers have none. The same accounts need no confirmed address and are never cleaned up.

## An address that was not confirmed

Since ADR 033 such an account can only come from a server that got email later. It cannot invite, upload receipts, change its address or store payment details: the first two are the ticket's, the last two send a mail to an address nobody proved. On a server without email nobody can confirm, so
nothing is refused. A mistyped address cannot be corrected; the account can be deleted and made again.

## What the clean-up may delete

This is the only code that deletes an account without its owner asking. So every doubt keeps the account: any row in any table that points at the person or their groups, deleted rows included; a second person in a group; a sign-in in the last 22 days; a mail that could not be sent. The list of tables comes from
the models, so a new one counts as "used" until somebody decides otherwise (`clean_up.SAYS_NOTHING`). Everything is asked again with the account and its groups locked.

**The confirm link works for 7 days instead of 3** (028). The mail before a deletion comes 8 days ahead and carries this link; it would otherwise be dead for most of that time.

## Blocking

`User.is_active = False`, sessions and devices deleted, nothing else written. Only somebody who has proved who they are is told that the account is blocked; everybody else gets the usual answer. It blocks an account, not a person: with a share link they can come back as a guest.

## The operator's page

Server-rendered, superusers only, no JSON. It shows addresses, because the operator has to find the account of somebody who writes to them, and no names, because nothing needs them.

## The privacy page

- The words are in the frontend, the facts that differ per server come from `GET /api/about/`. Two tests fail when a new table or a new outgoing address has no sentence.
- **`HOSTING` is a setting.** The ticket names AWS and `docs/deploy.md` recommends Oracle. The program cannot know where it runs, and a wrong name would be a false statement. An empty one is shown as missing, there and on `/admin/health/`.
- **The days of the backups are checked, not only stated.** `backup.sh` removes old pre-deploy dumps and repeats a failed erase at the remote; `watch_backups` raises the daily alarm when a dump, a move package or a database set aside by a rollback is older than the page says. It never deletes one.

### Addendum (ticket 090): who runs it, legal bases, rights

- **The page never says what kind of person or company the operator is.** `OPERATOR_ADDRESS` and `OPERATOR_REGISTER` are optional: a private person has no company number, so an empty one is no problem on `/admin/health/`.
- **Legal bases** (GDPR, Article 6(1)): the agreement (b) for what a person uses; an interest (f) for people without an account, for safety, for Google's button and for the demo; consent (a) for notifications only, because they are switched on by hand and can be switched off.
- **No company is called certified.** Whether one is on the list of the EU-US Data Privacy Framework changes, and the program cannot know it. The page names the two ways and sends people to the operator, as with `HOSTING`.
- **What the page promises must be possible.** Names cannot be changed in the app, so `manage.py correct_name` does it (`services/groups.py:correct_name`; names only, all groups or none).
- The page does not say that it is complete or that anybody has checked it.

## Rejected

- *Counting per member or per group only:* resets by leaving, or by making another group.
- *A counter table:* a second copy of what the rows already say.
- *Closing sign-up by rewriting `.env` from the page:* needs a restart. The switch is a row, and `.env` keeps the last word.

### Addendum (ticket 095): limits that count for everybody

The limits for reading receipts are not in `limits.py` but in `ai/spending.py`, and `exempt` is not asked there. They protect the operator's money and the threads of the app, so they are exact under load, and no account is free from them: not `before_084`, not `operator`, not a superuser. The promise of `before_084` is about what an account may store.
