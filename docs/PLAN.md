# Household expenses app — plan

Oct 12, 2026 · Kamran Huseynov

Source of truth for the plan. Tickets in `tickets/` implement it step by step.

## Goal and scope

Replace Splitwise (about €48 a year) with our own web app that costs about €13 a year, mostly the domain.

- **For us first:** shared household expenses, who owes whom, and clear analytics of where money goes.
- **Faster than Splitwise:** adding an expense takes two taps; bank exports come in as a whole month at once.
- **Open source later:** anyone can use it for trips or shared homes; ads are a possible later idea, not a goal.
- **Phase 2, separate:** a pantry and meal-planning module.

## Key decisions

| Topic | Decision | Why |
| --- | --- | --- |
| Build vs fork | Own app, not a Spliit fork | Python comfort, own repo and stars, full control |
| Access | Profiles sign in with Google or email and password; trip guests join by link and pick a name | The app must know you are the same person in every group; Google is one tap; email and password covers people without Google. Password reset comes with the email service at release; with it, a new account starts with a link in a mail. Guests need nothing |
| Currency | One currency per group, set at creation | Like Splitwise; debts never mix currencies |
| Foreign expenses | Original amount kept, converted to the group currency at that day's rate | Rates stored once a day against EUR (ECB); any pair is derived through EUR |
| Recurring amounts | Fixed per rule; users edit the rule when a price changes | The app can't know a price changed; variable bills like electricity stay manual. Since ticket 066 it notices a price change of a *tracked* payment, from the expenses themselves; a rule still changes only by hand |
| Mobile | Web app that installs to the home screen (PWA), no native app | One codebase, zero app-store cost |
| Hosting | Free tier server or free tunnel for testing; buy the domain only once it works | Target about €13 a year in total |

## How it works

(Diagram: three inputs — manual entry, bank import, Splitwise history — feed one core engine; outputs are balances and analytics. Pantry/meals is a later separate module.)

Every input becomes the same kind of expense record, so balances and analytics never care where an expense came from.

## Features

**Groups and people**

- A profile signs in with Google or with email and password, and has one main group (Home), which both partners can share as their main group.
- Any group you create or join with your profile becomes a sub-group linked to your main group automatically. You can unlink one, for example a work trip.
- Linking is per person: if you join a friend's trip, it feeds your Home, and the friend's own main group if they have a profile.
- Trip guests without a profile open the group link and pick a name. Their shares never appear in anyone's Home analytics.
- Anyone can leave a group, and a person's access can be ended. Their name, expenses and balance stay; new splits are between the others, and rules they pay are paused. They can come back under the old name through the link.
- Balances stay inside each group. Between two linked profiles, a "Move to Home" button moves a leftover trip debt into the main group as one visible entry on each side, for example "Rome trip: €200 moved to Home".

**Adding an expense (two taps)**

- Works without internet, in every group opened on this device before. The expense waits on the device, marked "Waiting to send", and goes out when the app is open and online. It arrives once, or stays with
  the reason. Balances and Insights then show the last known figures with their time; waiting expenses are not in them.
- One line is enough: `12.50 mercato`, also with a currency (`20 gbp taxi`) and `today` or `yesterday`. The fields below show how it was read. When two numbers could be the amount, the app asks.
- A description used before brings back its category and split.
- "Who and how" is one tap: Split equally, Only me, Only Bea, I paid all for Bea, or "Bea paid, split". With three or more people: the first two.
- "More" holds who paid, Custom %, exact amounts, shares, equal among some, and the currency.
- "Save and add another" keeps the date and payer; "Add again" on an expense copies it with today's date; Undo stays for 10 seconds.
- Each category remembers its default split, used when the description is new.
- Personal expenses don't affect balances but still count in that person's analytics.
- Up to 5 receipt photos or PDFs per expense, added at once or later. Only people who can see the expense can open them. The place a
  photo was taken at is removed. A deleted receipt is erased after 30 days.

**Categories (two levels)**

- Main types with sub-categories, copied from Splitwise's structure, for example Food and drink with Groceries, Dining out, Liquor.
- Five years of Splitwise history then maps one to one on import.
- Users can rename or add categories later.

**Recurring expenses**

- A rule holds amount, payer, split, category, and frequency (monthly on day N, or yearly on a date).
- A daily job creates the expense when it's due.
- A recurring page lets you edit the amount, pause, or skip one occurrence, and lists the known payments of the next 30 days.

**Budgets**

- A limit per category, monthly or yearly, for the whole Home or only for me. My own budgets are private unless I share them.
- A monthly budget can carry over what is left or overspent; limit and carried amount are shown apart.
- The app suggests a limit from the last six full months, and warns by push at 80% and when the limit is passed.

**Trips**

- A trip can have a first day, a last day and a budget, for the whole group or only for me (private unless I share it). They can be set when the group is made, or later in its settings.
- During the trip a card says what can still be spent today, by the date where the phone is, also in the currency used there. It works offline with the last known numbers.
- Flights, accommodation and everything dated before the trip are paid in advance and do not count per day. Each expense can be changed.
- When the trip is over, a summary says what it cost: per day, per person per day, by category and person, against the budget. It can be shared as an image or PDF without amounts and without other people's names.
- Compare trips puts all my finished trips in one table. A finished trip where everybody has paid moves to Settled.

**Shopping list (Pantry & meals, part 1)**

- A switch per group, off at first. One list for everybody in the group, sorted by the sections of a shop.
- `milk 2 l` is enough. The same product again raises the amount (500 g + 1 kg = 1.5 kg); things that cannot be added up stay two lines.
- Two phones in the shop see each other's ticks within seconds. Without a connection everything works, and nothing typed or ticked is lost.
- "Finish shopping" clears what was bought and can open a new expense with Groceries chosen. It never saves one by itself.

**Pantry (Pantry & meals, part 2)**

- What is at home, in the fridge, the freezer and the cupboard. "Finish shopping" fills it: one screen to correct or leave out lines. What is "not food" is marked once and never goes in.
- One tap each: used up, half left (or little left), opened. An amount is never needed.
- "Used up" offers to put the product on the shopping list; an "always have" product goes there by itself when the last one is gone.
- "Use soon" stands on top. Without a typed date a typical time is used and called an estimate; the app never says whether something can still be eaten.
- "Still there?" asks about at most five products nobody touched for long, at most once a week, and can be switched off.
- Two phones, offline, access and deletion: as for the list.

**Receipts into the pantry (Pantry & meals, part 3)**

- A photo of the receipt fills the pantry: from an expense, in the pantry, or at the end of a shopping. Claude, a service of Anthropic, reads it; a person checks every line before anything is added.
- Products already ticked are matched, and what came home a moment ago is not added twice. The same photo is read once. Corrected names are used the next time.
- If the total differs from the expense, the app says so and changes nothing.
- Off without a key on the server. The operator switches it on per account, with a limit in dollars per month. Each person agrees first to what is sent: the photo and the group's product names, nothing else.

**Meals from what is at home (Pantry & meals, part 4)**

- "What can we cook?": for how many, which meal, how much time, and only what we have or up to 3 things to buy. Claude suggests; the app checks every idea against the pantry and says what is at home, what is missing and why it was chosen ("uses Spinach, best before tomorrow").
- Basics such as salt are always there. Food rules per group: "never use" also removes a meal by the app itself; diet and dislikes are sent. A help, not a guarantee for allergies.
- Missing products go on the shopping list; "We cooked this" lowers the pantry once, also from two phones; "not this" keeps an idea away for 30 days.
- Favourites that can be cooked now are shown without asking. A meal on a day of the coming week keeps its products, so two meals cannot count on the same pasta.
- The same key, switch, limit and agreement as for receipts. Everybody in the group sees the ideas; only asking needs the switch.

**Bank import (Revolut, Wise first)**

- Upload the month's CSV; already-imported rows are skipped automatically.
- A review list needs one tap per row: shared, personal, or skip, with the category pre-filled.
- Shop rules remember choices, for example "Esselunga = Groceries, 50/50".
- More banks later, on request.

**Splitwise history import**

- A one-off import of all five years through Splitwise's free API, with exact paid and owed amounts per person.
- Safe to re-run: nothing duplicates.

**Balances and settle up**

- Who owes whom, per group, in the group currency.
- Recording a payment between people brings balances back to zero.
- With three or more people, debts are simplified to the fewest transfers.
- **Pay** shows how the other person can be paid: PayPal with the amount filled in, the Revolut or Wise name, the IBAN with the European QR code. Only somebody who owes a person sees these details. The payment is made in the bank's app; Sharelo asks afterwards and records it once.
- **Remind** shares a friendly text, and sends a notification to people with an account, at most once in 3 days.

**Open to strangers**

- Limits per account for groups, people in a group, expenses a day, imported rows and receipt storage. Accounts from before, and those the operator marks, have none. At a limit nothing typed is lost.
- An address that was never confirmed cannot invite or upload. An account nobody confirmed and nobody used is deleted after 30 days, with a mail before.
- The operator has a page with accounts and numbers, never expenses or names, and can block an account or close sign-up at once.
- A privacy page and terms, written from what the app does, with the operator's name and contact.

**Landing page and demo**

- Whoever opens the address without an account sees what Sharelo is, with real screens and invented data.
- The demo is one tap: an own copy of an invented household with a trip, budgets and a year of expenses. Everything can be changed. It sends nothing, reaches nothing outside itself and is deleted after 24 hours.

**Export**

- Any expense list, as filtered and sorted on the screen, as an Excel file or a CSV; also the tables of Compare people and Year in review.
- Each member has a column with their share. Payments have their own sheet in Excel and can be added to a CSV.

**Analytics**

- Spending per person and per category over time, counting each person's own share.
- Home analytics include every linked sub-group, converted to Home's currency at each expense's date.
- A switch shows trips either as one line per trip ("Rome trip: you €920, wife €780") or spread into their categories.
- Drill down from main type to sub-category, and from all trips to one trip.
- Look ahead: where the running month will end = spent so far, known payments still to come, and everyday spending estimated from the last three full months. Shown as a range, next to the usual month; for each monthly budget too.
- The detailed chart design is decided later, before that build step.

## Data model

Expenses are the source of truth: balances are always calculated from them, never stored. All money is stored as whole cents.

| Table | Holds |
| --- | --- |
| Profile | Google identity, name, main group |
| Payment details | Profile, Revolut, Wise and PayPal.Me name, IBAN with holder |
| Group | Name, currency, share link token |
| Member | Name, group, optional profile (empty for guests) |
| Group link | Profile, sub-group, main group, active |
| Expense | Description, amount, original amount + currency, rate used, date, category, split type, source, external id, import batch, recurring rule |
| Expense payer | Who paid how much (one or more members) |
| Expense split | Who owes how much |
| Settlement | A payment from one member to another; a "Move to Home" pair is linked to its twin |
| Category | Name, parent category (two levels) |
| Category default | Default split per category, per group |
| Trip budget | Group, owner (empty for the whole group), amount, shared or not |
| Shopping item | Group, name, amount and unit, note, ticked, finished (one row per adding, no person) |
| Pantry item | Group, name, amount and unit or "little left", place, best before, since, opened, used up (one row per pack, no person) |
| Product | Group, name, section, food or not, place, always have: only what somebody in the group said |
| Receipt reading | Group, check number of the photo, its lines and total for 30 days, when it was added |
| Receipt word | Group, text on a receipt, the name the group gave it |
| Food rule | Group, kind (basic, never use, diet, dislike), word; no person |
| Meal round | Group, the choices of one question, how often Claude was asked (at most 2), what was left out |
| Meal | Group, title, time, ingredients, steps, favourite, not this, how often cooked; never what is at home |
| Planned meal | Group, meal, day, cooked |
| AI call | Account, purpose, model, cost, tokens, time; no content |
| AI consent | Account, version of the text, agreed and taken back |
| Recurring rule | Amount, payer, split, category, frequency, next date, paused |
| Shop rule | Merchant text to category and split |
| Receipt | Expense, photo or PDF, file name on the server, size, SHA-256 |
| Import batch | Source, file or API, rows seen, created, skipped |
| Exchange rate | Date, currency, rate against EUR |

Source is manual, splitwise, revolut, or wise. The pair (source, external id) is unique, which is what stops duplicate imports.

## Build order and stack

We can drop Splitwise after step 3; each step ends with passing tests before the next starts.

1. **Core engine:** profiles, groups and linked sub-groups, two-level categories, expenses, payers, splits and presets, settlements and Move to Home, balances, debt simplification, currency conversion. Tests only, no screens.
2. **Recurring rules:** the rules and the daily job that creates due expenses.
3. **Web app:** Google or email-and-password sign-in, main group, create or join a group by link (guests by name), add an expense in two taps, expense list, balances, settle up, recurring page. Works on phone and installs to the home screen.
4. **Splitwise history import:** five years through the API.
5. **Bank import:** Revolut and Wise CSV, review list, shop rules.
6. **Analytics:** chart design agreed first, then built.
7. **Release:** hosting, domain, email service (Brevo free tier) for password reset and email verification, README, open-source licence, listing on alternative-app directories.
8. **Pantry and meals**, in an app of its own (`pantry`): shopping list (093), pantry (094), receipts (095), meals (096).

**Stack:** Django + Django REST Framework (backend), Vite + TypeScript (frontend, installable PWA), PostgreSQL, Docker Compose; pytest and vitest. Built with the spec-driven development light track. Developed in WSL; tested on phone through a Cloudflare tunnel.

**How we build (automated loop on Claude Routines, Max plan):**

- Tickets live in a `tickets/` folder with a status: ready, in-review, blocked, done.
- A builder routine runs hourly: it fixes PRs with requested changes first, otherwise builds the next ready ticket with tests and opens a PR.
- A reviewer routine (Fable 5.1, fresh session, no build context) starts on every PR opened or updated, reviews against the ticket spec, and either merges into `develop` or requests changes.
- A blocked ticket becomes a GitHub issue labeled `needs-operator`; the builder moves on to independent tickets.
- Kamran tests `develop` visually and merges `develop` into `main` when happy.

## Out of scope and open points

Not in the first version: native mobile apps, sending any email before the release step, banks other than Revolut and Wise, ads, the pantry module.

- [ ] App name (needed before buying the domain)
- [ ] Analytics chart design (before step 6)
- [ ] Rare currencies the ECB doesn't publish: a manual rate on the expense
- [ ] Where to host for real (before step 7)
