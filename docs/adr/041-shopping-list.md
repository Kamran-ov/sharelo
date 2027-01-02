# ADR 041 — Shopping list: two phones, no connection, one list

Status: accepted (ticket 093).

- **An app of its own.** Pantry and meals live in the Django app `pantry`. The column `Group.pantry_on` is the only trace in `ledger`, because the groups list and the group detail need it
  without another query. Code in `ledger` calls `pantry` only where it must know every table of a group (`purge_order`). Switching off hides the list and deletes nothing, and changes that waited on a phone are still taken.
- **Every adding is a row; a line is the sum of its rows and is never stored.** With one row per line, Ann's offline tick on "milk 2 l" would also take the litre that Bea added meanwhile.
  Ann's tick names the row she saw, so Bea's litre stays open.
- **A device sends changes, not the list as it thinks it is.** Each change has an id and names the rows the person saw. `pantry/services/shopping.py` says what each does when the row has changed meanwhile. Three rules decide most cases:
  a tick wins over a removal (somebody has it in the basket); the last edit counts, never the sum of two; an edit that finds nothing is said to the person (`gone`), because it holds what was typed.
- **An edit gives its values to the first open row it names that is still there** and removes the other open ones. If none is open, the ticked ones count as the line. Nothing left: `gone`.
- **`ShoppingChange` remembers every change that was carried out**, because browsers repeat a POST by themselves (ADR 030) and a repeated tick would undo somebody's untick. The id counts per group: one that is known in another group says nothing
  about this one. It also remembers `gone`, or a repeat after a lost answer would say "done" and the typed text would be lost. Refused changes are not remembered; they may be possible later.
- **The revision of a list is the id of its last change.** Ids are given while the group's row is locked, so they grow in the order of the changes. It is read before the rows: an answer may be newer than it says, never older.
  A device ignores an older answer, also in what it keeps for offline reading, there for one minute, because a restored database begins with smaller numbers.
- **Lines are made on the device only** (`lib/shopping.ts`), because they have to be right without a connection, with changes the server has not seen. The server's effect and the device's prediction run against the same cases
  (`backend/tests/fixtures/093_changes.json`), and so does the spelling rule (`093_name_keys.json`).
- **The changes wait in the store of the waiting expenses**, told apart by `v: 2`. A store of their own needs version 2 of the browser's database, and after a rollback the older app could not open it, with the expenses in it.
  The outbox reads only `v: 1`, in every version since 073.
- **An answer's list and the removal of the sent changes are one write.** Otherwise an app closed between the two shows a sent tick as open.
- **The list is asked for every 5 seconds** while it is on the screen. Eight threads serve everybody, so connections that stay open (WebSocket, server-sent events) are not an option.
- **No person is stored.** The ticket does not ask who ticked; what is not stored needs no rule for export, deletion or former members.
- **Amounts are whole thousandths** of g, ml or pieces. No floats, and "1.5 kg" is exact.

## Known limits

- **After a rollback, signing out loses waiting changes.** An older app keeps them but does not know them, so its sign-out erases them without asking. Before a rollback, open the app online once on each phone.
- A product that is new and added offline stands under Other until it is sent: the built-in words are only on the server.
- Nothing is erased while the group exists; `LIMIT_SHOPPING_PER_DAY` (2,000 changes per group) protects the disk. It is the one limit that counts per group, because no row says who made it.
- "egg" and "eggs" are two products.
