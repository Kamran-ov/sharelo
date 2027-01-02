# ADR 044 — Meals: Claude proposes, the pantry decides

Status: accepted (ticket 096). It builds on ADR 041 to 043.

## The check

- **Nothing in an answer can name a row of ours.** The products are sent as lines 1, 2, 3 …, and the list stays in memory. A number is turned into a product only through that list. Every other number, also the real key of a pack, means "not at home".
- **Meals are checked against products, not packs.** Packs are never summed in the pantry (ADR 042). For a recipe they have to be: two packs of 500 g are enough for 700 g. `meals.Stock` adds them up for one request and stores nothing.
- **"Not enough" is said only when it is known:** when every pack of the product has an amount in the needed unit. "Have rice" is enough rice.
- **Only the recipe is stored, never a verdict.** Somebody eats the spinach, and "everything is at home" would be wrong the next day. What is at home, missing or kept is worked out at each read.
- **The reason comes from our own dates, not from Claude.** So it cannot be wrong, and it cannot say that something can still be eaten.
- **A meal with one unreadable ingredient is dropped whole.** Cutting it would hide a product that is missing.
- **The typed date decides, an estimate does not.** A pack whose typed date is past is in no idea, and the page names it. A past estimate says nothing about the product, so it still counts, but is not preferred.

## Food rules

- **"Never use" removes too much rather than too little** (`food_words.mentions`): plurals, accents, the last vowel (uovo, uova), and the end of a word (walnuts for "nuts", and also coconut). It looks at the title, the words, our own product names and the steps. Whether something is *at home* is decided by the strict `same_product`. Their
  mistakes cost differently, so they are two functions.
- **It knows words, not recipes and not languages.** "Cheese" does not find Parmesan, and "noci" finds an English "walnuts" only when it points to our product "Noci". Claude gets the rules too, and the page says: no guarantee, always check the label, add a word in every language. A translation by us would look like a check and be none.
- **The diet and the dislikes are only sent.** The server cannot check them, and the page says so.
- **One word per request and per row**, so two people who edit at once never undo each other's "never use".
- **No person is stored with a rule.** It can say something about health or beliefs; with a name it would be much more. The price: nobody can show later who typed it.
- **Who types a rule has not agreed to anything.** The consent is the one of the person who asks. So the sentence that the words are sent stands at every field, for everybody who can see one, also guests. Whether that is enough in law is for the operator to decide before the first account is switched on (`docs/ops.md`, issue #159).

## Asking

- **Two tries are two requests.** One call may take 75 s and Cloudflare cuts at 100 s. The app sends the same question again when the server says so. The server counts the tries (`MealRound.tries`, at most 2, also in the database), whatever the app sends.
- **One question per group at a time**, for the same reason as one reading per photo. The other phone waits for the same result.
- **`max_tokens` is 6,000, not 16,000 as for receipts.** With more, a long answer would meet the time-out and keep the whole reservation. So it ends at a known cost.
- **Opening a result never calls.** Also not when the second try is still missing because the phone went away.

## "We cooked this"

- **The id of the change is made from the meal and the number of times it was cooked.** Two phones share nothing else. Both show the same number, so they make the same id, and the log of ADR 041 carries it out once. The next time has the next number.
- **The amount that was used is sent, unlike "what is left" in ADR 042.** That rule protects a change that can arrive twice; here the log does. And what somebody took while the screen was open stays taken.
- The kind `cooked` is made by the server only and never waits on a device.

## The plan

- **A planned meal keeps its products until it is cooked or its day is over**, in the order of the days. A later meal that wants the same pasta shows it as missing and says for what it is kept. Planning it is not refused: who plans for Friday wants to shop first.
- **An amount that cannot be compared counts as used up.** So rice without an amount is free for one planned meal. The other way round, two meals could count on the same last pack.

## Known limits

- How good the ideas are, how long Sonnet takes and what a question costs was not measured: the build had no key. `docs/ops.md` has the first checks.
- After a product is renamed, a favourite finds it only by one of its two words.
- "We cooked this" has no Undo. The packs can be edited.
- Ideas stay as long as the group, like packs.

## Rejected

- *Asking Claude to check its own meals:* a second call, and still no proof.
- *Sending the ids of the packs:* they say something about the size of the server, and an answer could name one of another group.
- *Storing who typed a rule,* to prove that they agreed: see above.
