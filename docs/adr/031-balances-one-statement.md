# ADR 031 — A balance is read in one statement, a whole report in one moment

Status: accepted (ticket 078).

Postgres runs the app in `READ COMMITTED`: every statement sees the newest committed state. Figures that must agree with each other
cannot come from two statements, or a save in between is half in the result. That gave 400 `balance_drift` for correct data, and on
the groups list a wrong balance with no error.

## Which tool for which read

| The answer needs | Use | Why |
|---|---|---|
| the four sums of a net (paid, owed, sent, received) | the one `UNION ALL` statement in `services/balances.py` (`_read_sums`) | one statement sees one state at every isolation level, also inside a transaction that has already read or written |
| nets **and** paid/owed figures | one call of `member_summaries`; take the nets from its rows | two calls are two states |
| sums plus other rows (share summary, exports) | `services/one_moment.py:one_moment()`, a `REPEATABLE READ, READ ONLY` transaction | one state for any number of statements |

## Why not `one_moment()` for balances too

- The isolation level must be set before a transaction has read anything. Move to Home reads the nets **after** taking its lock, and must see what committed while it waited.
- Inside another transaction `one_moment()` changes nothing, so a balance read there would be unprotected without anyone noticing.
- It costs three more statements.

## What stays

`balance_drift` is still raised when the nets of a group do not add up to 0. It now means what it says: the data is wrong. There is
no retry, because a retry would hide exactly that.

`nets_for_members` still does not check. It gets members of many groups, and one broken group must not take down the whole list.
