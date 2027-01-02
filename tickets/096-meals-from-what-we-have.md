---
id: 096
title: What can we cook? Meals from what is at home
status: in-review
risk: risky
depends_on: [095]
pr: 158
---

## Goal
Meal ideas that really use what is in the pantry, not random recipes with ten things to buy.

## Scope
1. Button **"What can we cook?"** in the pantry. Asks: for how many people, which meal, how much time, and either **only what we
   have** (default) or **up to 3 things to buy**. Last choices are remembered. Uses the connection, permission, limit and
   consent of 095.
2. Answer: 3 to 5 meals, those using **"use soon" products first**. Each shows time, what you have, what is missing, why it
   was chosen ("uses the spinach, best before tomorrow"), and steps when opened.
3. **The server checks every meal, it does not trust the answer**:
   - each "you have" ingredient must point to a real pantry line of this group; otherwise it counts as missing;
   - "only what we have": a meal with anything missing is not shown;
   - "up to 3 to buy": a meal with more than 3 missing is not shown;
   - amounts known on both sides in the same unit family are compared; too little is shown as "not enough", and counts as missing.
   If fewer than 2 meals remain, one more try at most. Then say honestly that there is not enough at home, with the nearest idea.
4. **Basics at home** (salt, pepper, oil, water, and so on): one list per group, editable, always counted as available and
   shown as such.
5. **Food rules** per group: "never use" products, diet (for example vegetarian), dislikes. Set once, sent each time. Meals with a
   "never use" product are removed by the server as well. The page says that this is a help and not a guarantee for
   allergies: always check the label. Rules are visible to the members of the group only, and the consent text of 095 says that they are sent.
6. Actions: **missing products to the shopping list**; **"We cooked this"** opens a screen to confirm what was used, then
   updates the pantry; **save** a meal as favourite; "not this" so that it is not suggested again soon.
7. Favourites cooked from the pantry are shown for free, without a call: "You can cook these now".
8. **Plan**: put a meal on a day of the coming week. The plan counts products already promised to another planned meal as
   used when the next suggestions are made.
9. Opening a suggestion again, or the other person opening it, makes no new call. Answers in the user's language.

## Notes
- Sent: product names, amounts, dates, basics, food rules and the choices of point 1. No names, emails or money data.
- Tests use stored fake answers only. `docs/ops.md` gets a check for the operator with 10 real pantry products.

## Acceptance
- Fake answer with an ingredient that is not at home: shown as missing, and the meal is hidden in "only what we have"
  (pytest, KEY).
- Fake answer pointing to a pantry line of another group: treated as missing, nothing leaks (pytest, KEY).
- A "never use" product inside a meal: meal removed, also with capital letters and in the plural (pytest, KEY).
- "We cooked this" on two phones at once lowers the pantry once (pytest, KEY).
- Two planned meals cannot both use the last 500 g of pasta (pytest).
- Favourites that can be cooked now make no call (pytest).
- Empty pantry: says what to do, no call (test).
- Whole round on a phone: suggest, missing to the list, cooked, pantry lower (e2e with a fake answer).
- Screenshots light/dark, both viewports: choices, results, not enough at home, plan.
