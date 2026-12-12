# ADR 008 — Which errors become 4xx, and which stay a loud 500

Status: accepted (ticket 038)

## A refusal is a `LedgerError`; the handler only backs it up

**Decision.** Every known refusal is raised as `LedgerError(code)` where it is detected, and
`accounts/api/errors.py:STATUS` gives its status. Query-string values are parsed only by
`sharelo/params.py` (`int_param`, `date_param`, `month_param`, `choice_param`), which raise a
`LedgerError` whose detail names the parameter (`category='²': expected an integer`).
Integers are ASCII digits inside the Postgres `integer` range; dates are years 1900–2999.
JSON integers (`StrictInt`) and body dates (`BoundedDate`) carry the same bounds.

**No blanket `ValueError` → 400.** A `ValueError` from deeper code is a programming error; mapping
it to 400 would make a real bug look like the caller's mistake. It stays a 500 and is noticed.
The route table `tests/test_api_bad_params.py` proves that no listed query value or path id
reaches one.

## Database errors: only a race is 409, only the caller's value is 400

| Error | sqlstate | Answer | Log |
|---|---|---|---|
| `IntegrityError` unique violation | `23505` | 409 `conflict` | WARNING, constraint + sqlstate |
| `IntegrityError` exclusion violation | `23P01` | 409 `conflict` | WARNING |
| `OperationalError` deadlock / serialization failure | `40P01`, `40001` | 409 `conflict` | WARNING |
| `DataError` numeric out of range / string too long / invalid text | `22003`, `22001`, `22P02` | 400 `invalid_parameter` | WARNING, sqlstate |
| any other `IntegrityError` (CHECK `23514`, NOT NULL `23502`, FK `23503`) | — | **500** | ERROR, constraint + sqlstate |
| any other `DataError`, any other `OperationalError` | — | **500** | ERROR (Operational: Django's own) |

Two writers racing for one unique row is a real conflict and "try again" is the right answer.
A CHECK, NOT NULL or foreign-key violation means our code wrote a row it must not write: that
is a bug, and reading it as "conflict" would hide it. A database that is down is never "try
again" either. Logs carry the constraint name and sqlstate, never values or SQL parameters.

**Named case on the `22003` backstop.** A foreign amount that fits the `integer` range as sent
can still overflow after conversion to a weak group currency (EUR → IDR at ~17 000×). Python
integers never overflow, so the value reaches SQL and Postgres refuses it with `22003`; the
answer is 400 `invalid_parameter` and nothing is written
(`test_foreign_amount_that_overflows_only_after_conversion_is_400`). It is caller input: the
amount chosen is too large for that group's currency.

## Conflict refusals are 409, raced or not

`budget_exists`, `duplicate_rule` and `member_already_claimed` are 409 whether the duplicate
came from a race or a second click. The codes are unchanged; the frontend keys on codes.
`profile_already_in_group` / `already_in_group` stay 400 (the caller's own state).

A racing "remember for this shop" (`save_rule(upsert=True)`) that loses the one-live-rule
constraint re-reads the winner's rule and updates it once, inside its own savepoint.

## A racing bank upload is not a conflict

Two uploads of the same file at the same time both answer 201: one batch counts the rows as
created, the other as skipped (`ON CONFLICT DO NOTHING`). That is exactly what a sequential
re-upload answers (ticket 020: "0 new"), and a race loser must look the same as a re-upload.
This deliberately differs from ticket 038's Acceptance line "the rest 409". Rows are inserted
sorted by `external_id`, so two overlapping uploads lock rows in the same order and cannot
deadlock; a deadlock that still happened would be the 409 above.

## Unknown API paths are JSON

`re_path(r"^api/", api_not_found)` after the API includes answers `{"code": "not_found"}` with
404, so a non-numeric id (`expenses/not-a-number/`) reads like a missing numeric one.

## Addendum (ticket 061)

"A racing bank upload is not a conflict" holds when the loser carries the same rows. Two files
holding *different* parts of one payment are not that case: under READ COMMITTED both would read
"nothing held under this key", both insert `bkref:<fid>:<ref>`, and ON CONFLICT would swallow the
loser's other part as a duplicate. So an upload with any reference-read row takes
`SELECT … FOR NO KEY UPDATE` on its group row, inside the staging transaction, before that read.
NO KEY UPDATE conflicts with itself but not with the KEY SHARE every FK insert into the group
takes, so expenses and reference-less uploads never wait on it. No other path locks a pending row
and then the group (account delete locks groups first, then rows), so the lock adds no deadlock.
Tests: `backend/tests/test_bank_split_payment_races.py`.
