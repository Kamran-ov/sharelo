# ADR 030 — Adding offline: an id from the device, one way for every Save, and what stays in the browser

Status: accepted (ticket 073). Replaces the last paragraph of ADR 001.

- **Every expense has an id made on the device**, sent as `client_id` and stored as `external_id = "app:<uuid>"` with `source = manual`. The existing unique constraint is the guard,
  so there is no migration. The rules live in `ledger/services/expenses.py` (`find_by_client_id`, `create_once`, `delete_by_client_id`).
- **The id is looked up before anything else is checked.** A repeat is the same expense also when its category or the group's people have changed since, and also when somebody deleted
  it meanwhile: then it stays deleted.
- **Not only the app repeats a request.** When an answer is lost on a connection that was used before, Chromium sends the POST again by itself, six more times within a second (measured in
  `offline.spec.ts` with the server ignoring the id: seven expenses). So a lost answer could make duplicates also before this ticket, without a second tap.
- **Every Save goes through the device first**, online too: written to IndexedDB, sent, and removed after a 200 or 201. There is one way to test, and closing the app during a save loses nothing.
- **An expense changed after an undecided request gets a new id**, and the old one is taken back first (`DELETE …/by-client-id/…`). Under the old id the server would answer "already there" and
  the change would be lost. Into another group it always gets a new id, because the old one may be used in the first group.
- **A split that depends on the group's people waits for the person** when somebody joined meanwhile. "Split equally" between two would otherwise become three.
- **A server error is not "offline".** It has its own words, with number and time of the tries.
- **What may stay on the device** is a list of addresses in `lib/savedReads.ts`; every GET address needs a line there, or `guard/saved-reads.test.ts` fails. Nothing about the bank, searches, files, budgets
  or the account. A saved answer is shown only when the server does not answer, never first, so nobody sees old figures for a moment.
- **When it goes:** at sign-out and account deletion everything; when the server says that somebody else, or nobody, is signed in, the saved answers. Waiting expenses of a session that ended by itself stay,
  because nothing may vanish silently; others see only their number. Every clean-up raises a counter, and an answer asked for before it is not written after it.
- **The app starts offline from the precached `index.html`** of the same build as the precached scripts. Page loads are never cached at runtime: after a deploy such a copy could point to scripts the
  service worker does not have, and the waiting expenses could not be reached. `scripts/check-shell.mjs` checks each build. Workbox offers its timeout only together with a runtime cache, so
  the four seconds are a small plugin in `vite.config.ts`.
- **No sending in the background.** iPhone has none, so the app promises none.

## Rejected

- **Background Sync:** Chromium only, and a second way to send.
- **Encrypting the data on the device:** the key would lie beside it, and who holds the unlocked phone can open the app.
- **A library for the database or the query cache:** two small stores do not need one, and what is kept must be decided per address.

## Known limits

- An iPhone clears websites that were not opened for 7 days, unless Sharelo is on the home screen. The waiting list says so there.
- A request that is stuck somewhere and arrives after its own `DELETE` would still create the expense. It would be visible in the list.
