---
id: 069
title: Add an expense in seconds
status: in-review
risk: normal
depends_on: [068]
pr: 107
---

## Goal
Replacing Splitwise started with "too many clicks to set payer and percentage" and awkward "I paid only for myself"
expenses. Make the common cases one or two taps. Phone first; the desktop panel gets the same logic.

## Scope
1. **One line**: typing `12.50 mercato` fills amount and description. Also `mercato 12,50`, a currency (`20 gbp taxi`)
   and a date word (`yesterday`). What was understood is shown in the fields before saving. Nothing is guessed silently.
2. **Who and how, as buttons** instead of a form, using the presets the app already has: `Split equally`, `Only me`,
   `Only <other>`, `I paid all for <other>`, `<other> paid, split`. Groups with more people: the first two plus "More".
3. **Remembers**: choosing or typing a description used before fills category and split from merchant memory (030),
   including things typed by hand. The last used choice per group comes first. A suggestion never overwrites something
   the user has already set in this form.
4. **Repeat**: "Add again" on an expense opens the form pre-filled with today's date.
5. **Save and add another** keeps group, date and payer.
6. **Undo** for 10 seconds after saving.
7. Phone home-screen shortcut "Add expense" opens the form in the last used group (PWA shortcut).

## Acceptance
- Usual expense (amount, known description, usual split) saved in at most 3 taps besides typing (e2e counts taps, KEY).
- "Only me" gives exactly the same payer and split rows as the existing personal preset (pytest).
- Parser tests: both number orders, comma and dot, thousands, currency, "7 days pass 20" must not become 7.00.
- A manually set category stays when a suggestion arrives later (vitest, KEY).
- Undo removes the expense and restores balances; after a double tap on Save there is one expense (e2e).
- Screenshots light/dark, both viewports.
