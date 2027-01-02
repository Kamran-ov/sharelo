# ADR 042 — Pantry: packs, one queue for two lists, and estimates

Status: accepted (ticket 094). It builds on ADR 041.

- **One row is one pack, and packs are not summed.** "Opened" and a date belong to one pack; a sum of three could not say which. Only rows without an amount and without a typed date are shown as one line, because "have milk" twice is still "have milk".
- **Two lists, one queue, one log, one order.** Finishing a shopping fills the pantry, and using something up fills the list. In two queues "used up" could arrive before the "finish" that brought the product. `pantry/services/changes.py:carry_out` is the one way
  to change either list; `state.py` holds both while a request runs; what each change does is in `shopping.py` and `pantry.py`.
- **A product comes home with the change that finished its row, and with no other.** Not with the ids of the change or of the pack, because a second phone makes its own. When the other phone finished a part of a line before, the pack gets the amounts of the rest.
- **The server decides what is food**, by the group's mark, else by the section. A phone that was offline may not know the mark. Typing refuses only what somebody marked: who types a product that just its section calls "not food" means it.
- **A device sends a place only when somebody chose it.** The server then remembers it for the product. A default that a phone guessed offline must not become the group's word.
- **Back on the list once per pack (`PantryItem.listed`), and not while the product is on the list or in the basket.** The first stops a late phone after the product was bought again, the second stops two packs. Only the name goes on the list.
- **"Nobody has touched it" is `touched_on IS NULL`, never a comparison of days.** Every change of a pack sets it. So an untick after "finished" takes out a pack that is as it came, also on the same day, and leaves one that somebody has changed or confirmed.
- **Changes say what is, not what to do with it.** "Half left" is sent as the amount that is left: two people who both halve 2 l leave 1 l.
- **New kinds of change wait on the device with `v: 3`.** The app of 093 reads `v: 1` and `v: 2` only; its prediction fails on a change without `items`. `finish` keeps `v: 2`, so an older app still ends the shopping.
- **Both lists of an answer and the removal of the sent changes are one write**, for the reason of ADR 041. The answer has the pantry only after a change that can touch it, because it can be long and most changes are ticks.
- **Estimates.** Typical days per section and place stand in `pantry/services/typical.py` and nowhere else; the device gets them with the pantry, so the date is right offline and after midnight. They are ordinary household values, not from an authority.
  They only sort the page, are always called "Estimate", are never stored and never sent back. A test reads the page's words: nothing says that something can or cannot be eaten.
- **"Still there?" is a question of one device.** Its answers reach everybody; when it was last asked and whether it is off stay in the browser.

## Addendum (ticket 096)

- **The date of a pack is also worked out on the server** (`typical.use_by`), for questions about meals. It is the same rule as `lib/pantry.ts:useBy`, and both run against `096_use_by.json`: change both. An estimate is still never stored; to Claude it is sent with the word that it is one.
- **The kind `cooked`** (ADR 044) takes the amount that was *used*, the one exception to "what is, not what to do with it". It is made by the server only and has an id both phones know.
- **Packs are added up per product for a recipe, in memory.** On the page and in the table they stay packs.

## Known limits

- **A `finish` that waits on a phone during a rollback loses its pantry part.** The app of 093 sends it, its server ignores `put`, and the id of the change is used up. After the next update those products are not in the pantry. The list itself is right.
- Other waiting changes of the pantry lie unseen until the newer app is back. Signing out in the older app erases them without asking (ADR 041, "Known limits"). Before a rollback, open the app online once on each phone.
- A pack that two rows brought stays when one of them is unticked, with its whole amount.
- An always-have mark belongs to a name. After renaming a pack, the new name has its own mark.
- Packs are never erased while the group exists.
