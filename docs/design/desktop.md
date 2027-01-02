# Desktop design rules

Ticket 052 built the desktop frame and its building blocks; 053–055 build the screens on them.
Every desktop screen follows this page. Decision record: `docs/adr/017-desktop-components.md`.

**The rule above all:** a desktop screen is designed for a big screen, a mouse and a keyboard —
see many rows at once, compare, sort, filter, edit in place, act on many items. Wider cards, card
grids or a centred phone column on a big screen are a failed result.

## Breakpoint and the one switch

- Desktop from **1024 px** wide; below it the phone layout, unchanged.
- `frontend/src/desktop/useIsDesktop.ts` (`DESKTOP_QUERY`) is the only place the breakpoint
  lives. No `lg:`/`xl:` variants in phone pages; no second media query anywhere.
- `App.tsx` keeps one route tree for both layouts; only the frame changes. Crossing 1024 px keeps
  the URL, so the page, its URL filters and the server data stay. Everything else on the page is mounted again.
- **The layout waits while something is open that a swap would throw away** (088, ADR 017 addendum): a panel, sheet,
  dialog, full-screen photo, print view, a notice with Undo, a cell being edited, the bank format editor, a Splitwise
  import with a key or file. It follows the window as soon as the last of them closes. `Sheet`, `SidePanel` and `Dialog`
  do this themselves; anything else that opens calls `useHoldLayout()` (guard `guard/hold-layout.test.ts`). Never hold
  for something that is only mounted: the layout would stop following the window, and nothing would say so.
- Accepted, not a bug: a swap still loses marked rows of a table, an open filter menu, and small forms written directly
  on a settings page (a new budget, a shop rule).
- Without `matchMedia` (jsdom, old browsers) the answer is phone.

## Grid

| Part | Size (token in `tokens.css`) |
|---|---|
| Sidebar | `--sidebar-width` 248 px, collapsed `--sidebar-width-collapsed` 64 px |
| Top bar | `--topbar-height` 56 px, sticky |
| Main area | fills the rest, `max-width: --content-max` (1600 px), gutters `--space-6` |
| Side panel | `--panel-width` 480 px from the right edge; while a panel is open the top bar and the main area get the same right padding (`html[data-panel-open]`), so neither is hidden under it |
| Table row | `--table-row-height` 40 px; dense tables `--table-row-height-compact` 32 px |

Sizes are tokens like colours: add a token (and mirror `docs/design/tokens.css`, then
`make icons`) rather than a pixel literal. Use them as `w-(--token)` classes.

## Sidebar

- Logo; **Home** (`/groups`, the groups overview table, 055); **Import** (`/import`, 058, profiles
  only); a compact "Search groups" field
  (name only, local to the sidebar); the groups as on the list (056): the main group first with
  the coloured "Main · Home" tag (`--tag-main`), then Active, then "Settled · n" and "Hidden · n"
  collapsed (per device, `sharelo.sidebar.open.*`); with more than 10 settled groups, Settled is
  nested by the year of last activity ("2025 · 6"); a section holding the current group, or any
  section while searching, is shown open; "just you" on solo groups (036); under the **current** group only, its sections: Expenses, Balances (not in a solo
  group), Recurring, Insights, Import.
- **Account area** at the bottom (059), on every page: the person's name (a guest: "Guest"),
  "Group settings" (current group), "Settings" (the app's Settings, `/settings`, 058) or, for a
  guest, "Create account", and **Sign out** (`desktop/useSignOut.ts` → `lib/push.ts:signOut`; a
  guest first gets the `GuestSignOutBody` warning in a SidePanel). The groups overview header has
  no Sign out of its own.
- **Resizable** (059): a drag handle on the right edge (`role="separator"`, ←/→ 16 px, Home/End,
  double-click or Enter resets to the 248 px token) from 200 to 480 px, remembered per device in
  `localStorage["sharelo.sidebar.width"]` (written once when a drag ends, on release, cancel or
  lost capture). The shell sets `--sidebar-width` on its root (`DesktopShell`); a width that
  depends on the sidebar reads `--sidebar-width` inside the shell, never the token value. A narrow
  window caps it without forgetting: shown = `min(stored ?? 248, max(200, viewport − 760))`
  (`Sidebar.tsx:effectiveWidth`, `MAIN_MIN_WIDTH = 760`), so at 1024 px it is at most 264 px.
  Group names truncate only when they do not fit, with the full name as the link's tooltip.
- Collapsible to icons; every icon keeps its name (`sr-only` label + `title`). Remembered per
  device in `localStorage["sharelo.sidebar.collapsed"]`, every access in try/catch.

## Top bar

Group name with a keyboard switcher (↑/↓/Enter/Esc; keeps the section, Balances → Expenses in a
solo group), the group currency, the one search box, and the one primary button, **Add expense**.

Search (059: the only expense search box on desktop; `/` focuses it): on the Expenses page
(group or `home=1`) it **is** the table's text filter — it writes the URL `q` 300 ms after the
last keystroke (Enter at once, Esc clears), keeps every other param, and takes the URL `q` only
when it differs from the last value it wrote, so its own echo never rewrites typing
(`desktop/useUrlSearchText.ts`); the page shows `q` as a removable chip and Clear all empties it.
On other pages Enter opens `/g/<id>/expenses?q=…` (outside a group the main group's Home list
with `home=1`; disabled without a main group).

## Tables (`desktop/ui/DataTable.tsx`)

- Sticky header. Amount columns `align: "end"`: right-aligned, `tabular-nums`. Text columns start.
- Sort: click or Enter on a header cycles ascending → descending → none, `aria-sort` on the
  header; numbers sort as numbers; ties keep their order. Server-sorted data passes
  `sort`/`onSortChange`.
- Selection: checkbox per row, header checkbox selects every row of the table; indeterminate when
  partial. The bulk bar appears with ≥ 1 selected: "N selected", the screen's actions, Clear.
  With server paging (`hasMore`) select-all means the **loaded rows only** and the bar says
  "· more not loaded"; bulk actions receive only loaded rows.
- Header labels (062): `selectHeader` puts visible text beside the select-all box — the bank
  review says "Select" so it is not read as its Include column. A column whose header is a control
  passes it as `headerCell`: rendered straight into the `<th>`, never inside the sort button, so
  that column has no sort control (one click never both sorts and toggles). The bank review's
  Include box is one: checked / unchecked / mixed over every row the chip and filter show (all
  table pages), acting on `include` only (`lib/bankImport.ts:includeState`/`includeTargets`).
- Keyboard: one row in the Tab order (roving focus); ↑/↓ move (across pages), Home/End, Enter
  opens, Space selects, → moves into the row's editable cells, F2 edits the first one.
- 1,000+ rows: client pages of 100 (`pageSize`), "Rows 101–200 of 1,500"; only one page is in the
  DOM. Server paging adds "Load more" after the last page.
- States: the 038 rules — `LoadingBlock`, `LoadFailure` with Retry, an empty text that says what
  would be here. Never an empty table without words.

## Inline editing (`EditableCell`)

Kinds `text`, `amount`, `date`, `category` (`CategoryCombo`: "Parent › Child", type to filter,
↑/↓, Enter), `select` (057: a native select, picking a choice saves) and `multiline` (057: a
textarea — **Enter saves, Shift+Enter adds a new line**, the text is sent exactly as edited).
A column's `intercept` runs instead of the editor: when it returns true (the cell cannot edit in
place) nothing starts editing — the expenses table uses it to open the side panel at the payer or
split field (`lib/inlineEdit.ts`, one rule for which cells edit, refuse or open the panel). Start with double-click, Enter or F2 on the cell; **Enter saves, Esc cancels, Tab
saves and moves on**. Amounts are parsed to integer cents with `lib/money.parseAmount`; an
unparseable amount says "Enter an amount" and saves nothing. A server error shows under the cell
(`role="alert"`, `aria-invalid`) and the editor stays open with what was typed. An unchanged
value closes without a request.

## Panels, dialogs and sheets

| Use | When |
|---|---|
| `SidePanel` | details, edit, add — anything the person fills in while the list stays useful. Not modal, no scrim, Esc closes, focus in on open and back to the opener on close |
| `Dialog` | a confirmation or a short read (shortcut list). Modal, focus starts on Cancel, Tab trapped, Esc = Cancel |
| phone `Sheet` | never on desktop for a screen that has a desktop layout |

Add/edit expense is `desktop/ExpensePanel.tsx`: every field at once (amount + currency,
description, category, date, payer, split with the phone's presets plus its three Advanced
modes — Exact amounts, Shares, Equal among some — inline, no "Advanced" fold),
Ctrl/⌘+Enter saves, Delete asks in a `Dialog`. Its state and request body come from
`pages/expenseForm.ts:useExpenseForm`, the same hook as the phone sheet; its writes from
`pages/useExpenseActions.ts`. A desktop screen never builds a request body of its own.

## Filter bar (`desktop/ui/FilterBar.tsx`)

One row above a table: From, To, Category, member, Clear all (only when something is set,
including the top-bar search `q`; keeps the `home` scope). No search field since 059: the top
bar's box is the one search box. The expenses table (057) adds `amount`: an Amount range
(`desktop/ui/AmountRange.tsx`: Min/Max inputs + a two-thumb slider over the list's
`summary.amount_min/max_cents` rounded outward to whole units; no bounds → no slider, equal
bounds → disabled slider, inputs always work; the slider writes on release) and a Split
multi-select. Controlled by the 032 `Filters`; the page keeps them in
the URL with `fromSearch`/`toSearch`.

## Keyboard

| Key | Does |
|---|---|
| `N` | Add expense (any route), with the cursor in the one-line field |
| `/` | Focus search |
| `G` then `E` / `B` / `I` / `R` (within 1.5 s) | Expenses / Balances / Insights / Recurring of the open group, else the main group; `G B` in a solo group does nothing |
| `?` | Shortcut list |
| Esc | Close the panel or dialog on top |
| Ctrl/⌘ + Enter | Save the expense panel |

Shortcuts never fire while typing (input, textarea, select, contenteditable), with Ctrl/⌘/Alt held,
or under a modal dialog. Everything is reachable by Tab; the focus ring is the global
`:focus-visible` outline in `--brand-primary`.

## Light and dark

Only tokens (the 023 guards apply in `desktop/` too). Every screenshot is taken in both modes.

## Screens built (053)

| Route | Desktop component | Phone page (unchanged DOM) | Shared hook |
|---|---|---|---|
| `/g/:id/expenses` (+ Home `home=1`) | `desktop/screens/DesktopExpenses.tsx` | `pages/Expenses.tsx` | `pages/useExpenseList.ts`, `useExpenseActions.ts`, `lib/expenseRows.ts` |
| `/g/:id/bank-import` | `desktop/screens/DesktopBankImport.tsx` (+ `DesktopBankFormatWizard.tsx`) | `pages/BankImport.tsx`, `BankFormatWizard.tsx` | `pages/useBankImport.ts`, `useBankFormatWizard.ts` |
| `/g/:id/splitwise-import` | `desktop/screens/DesktopSplitwiseImport.tsx` | `pages/SplitwiseImport.tsx` | `pages/useSplitwiseCsvImport.ts` |
| `/import/splitwise` | `desktop/screens/DesktopSplitwiseApiImport.tsx` | `pages/SplitwiseApiImport.tsx` | `pages/useSplitwiseApiImport.ts` |
| `/g/:id/recurring` | `desktop/screens/DesktopRecurring.tsx` (+ `RulePanel.tsx`) | `pages/Recurring.tsx`, `RuleSheet.tsx` | `pages/useRuleForm.ts` |
| `/g/:id/balances` | `desktop/screens/DesktopBalances.tsx` (+ `BalancePanels.tsx`) | `pages/Balances.tsx`, `SettleSheet.tsx`, `MoveToHomeSheet.tsx` | `pages/useSettleForm.ts` |

`App.tsx` picks the element per route with `useIsDesktop()`; the URL is the same for both.

Rules these screens add:

- **Server-paged lists sort only what the server sorts.** Expenses sort on every column (057)
  through the `sort` parameter (a client sort would order 50 loaded rows); Notes is not sortable,
  and Home (`home=1`) has no Paid by / My share sort. The chosen sort is remembered per device
  (`localStorage["sharelo.expenses.sort"]`, `lib/expenseSort.ts`); the URL's `sort` wins.
- **Expenses cells (057)**: Date, Description, Category, Amount, Paid by (`select` of the group's
  members), Split (the form's simple choices for the group size, "Custom…" opens the panel) and
  Notes (`multiline`) edit in place in a group; each sends the edit form's body (`buildPatchBody`,
  Notes alone `{notes}`). A multi-payer row or a split the form cannot read opens the panel at
  Paid by; a percentage/exact/shares split opens it at Split. A solo group has no Paid by / Split
  editor. Home rows and the phone never edit in place.
- **A totals row always says what it sums**: "All N filtered", plus "50 of 312 loaded" while more
  pages exist. A footer figure that is not the column's sum gets its own label ("Our share" is the
  household figure, not a sum of the My share column).
- **Inline amount edits follow one rule** (`lib/inlineAmount.ts:inlineAmountBlock`): exact splits,
  several payers and foreign amounts are refused in the cell with the reason, and nothing is sent.
- **Bank review choices are saved as they are made** (064, `pages/useRowDrafts.ts`, shared with the phone):
  "Saving…", "Saved", or "Not saved: …" with Retry (`components/DraftStatus.tsx`). Import still sends the rows as
  shown, in one `resolve-chosen` request. A flagged row is sent with `add_anyway` only when the person
  included it while seeing that flag.
- **Home scope has no selection**: bulk actions are per group.
- Dates in tables never wrap (`whitespace-nowrap tabular-nums`).

## Insights dashboard (054)

| Route | Desktop component | Phone page (unchanged DOM) | Shared hook |
|---|---|---|---|
| `/g/:id/insights` | `desktop/screens/DesktopInsights.tsx` (+ `desktop/insights/{charts,KpiStrip,InsightsPanel}.tsx`) | `pages/Insights.tsx`, `InsightsGroup.tsx` | `pages/useInsightsData.ts` |

The drill-down routes `insights/category/:cat` and `insights/trip/:trip` stay the phone pages on
both layouts (deep links keep working); the desktop dashboard never navigates to them.

- **One period reader.** `lib/insights.ts:readPeriod` is the only code that reads the period from
  the URL and picks its default, for both layouts (`?view=month|year&period=…`, desktop also
  `?view=range&from=…&to=…`). An invalid range shows its reason and the month of `from`; the phone
  shows a range URL as the month of `from` with the notice "Date ranges are shown on a wide screen".
- **Charts** (`desktop/insights/charts.tsx`): plain HTML/CSS like 027, no chart library. One
  tooltip per chart, shown on hover **and** keyboard focus (`role="tooltip"`, `aria-describedby`);
  every mark's `aria-label` carries the same text. Every chart card is `components/charts.tsx:
  ChartCard` with "Show as table".
- **Figures come from the API only.** A KPI tile that does not apply to the period says why ("Compare
  needs a whole month or year"). The budget tile counts budgets by state, never sums limits
  (level-1 and level-2 budgets overlap). It counts the rows shown: everyone's, or the chosen person's (071).
- **Clickable numbers open their expenses.** Category bars, change rows, budget rows, Fixed, trips
  and days open a `SidePanel` whose state is `?panel=` (Back closes it, reload keeps it); a month or
  year column selects that period. The panel's table reads the expense list API; its footer is the
  figure that equals the Insights figure (group: `summary.total_cents`; Home with trips as lines:
  the main group's `our_share_cents`; Home spread and Fixed: `home/expenses/` `our_share_cents`; a
  trip: the trip's own list in its currency, labelled, with the Home figure next to it when the
  currencies differ). Fixed uses `source=recurring`, which is the rule-created set
  (`tests/test_insights_fixed_list.py` guards it). Flexible, member figures and subscriptions are
  not links: no list filter shows exactly those amounts.
- **Look ahead (080):** `components/LookAhead.tsx`, the phone's card, is the first of the details, only in the running month, and also when nothing is spent yet. The last tile
  is "Expected by <last day>" with the range below it, unless there are budgets to count. Next 30 days on Recurring is `components/NextPayments.tsx` on both layouts.
- **Trip card (081):** `components/TripCard.tsx`, the phone's card, is above the filters on the Expenses screen of a trip; its figures stand in three columns, so that the table stays in sight.
  Dates and budgets are edited in a `SidePanel`.
- **Pay and Remind (083):** `components/{Pay,Remind}.tsx` stand in a `SidePanel` opened from the row's actions, the same content as the phone's sheets. The question "Did you pay …?" of an earlier visit (`PayQuestions`) is a card over any page, not modal. The QR code uses `--qr-dark` on `--qr-light` in both colour schemes.
- **Shopping list (093):** `components/ShoppingList.tsx` is one component for both layouts. On the desktop the basket stands beside the open lines; a line's form and Finish are a `SidePanel`.
- **Pantry (094):** `components/Pantry.tsx` is one component for both layouts, with Fridge, Freezer and Cupboard side by side on the desktop. The sidebar has "Pantry" under "Shopping"; on the phone both are one tab with a switch on top (`ListSwitch`).
- **Reading a receipt (095):** `components/ReadReceipt.tsx` is a full page over everything on both layouts (`max-w-[640px]` in the middle on the desktop), not a `SidePanel`: it can be opened from the expense panel, and two panels would cover each other. "Add" stays at the bottom while 40 lines scroll.
- **Meals (096):** `components/Meals.tsx` at `/g/:id/meals` is one component for both layouts, opened from the pantry page and without an entry of its own in the sidebar. Ideas, favourites and the plan are cards, two side by side on the desktop. "We cooked this" and the food rules are a `SidePanel`; the consent is the full page of 095.
- **Finished trip (082):** `components/TripFinished.tsx` takes the trip card's place. The summary (`DesktopTripSummary`, `/g/:id/trip`) is one band and two columns of the year in review's cards; Share is a `SidePanel`.
  Compare trips (`DesktopTripCompare`, `/trips`) is a `DataTable` whose rows come sorted, so that a trip without a rate stays last.
- Panel rows are read-only; "Open in Expenses" opens the panel's exact filter on the Expenses page.

## Remaining screens (055)

| Route | Desktop component | Phone page (unchanged DOM) | Shared code |
|---|---|---|---|
| `/groups` | `desktop/screens/DesktopGroups.tsx` | `pages/Groups.tsx` | `Groups.tsx:useNewGroupForm`/`NewGroupFields`, `GuestSignOutSheet.tsx:GuestSignOutBody`, `lib/push.ts:signOut` |
| `/g/:id/settings` | `desktop/screens/DesktopSettings.tsx` (+ `desktop/settings/*`) | `pages/Settings.tsx` | `lib/defaultSplits.ts`, `ShopRules.tsx:presetBody`/`whoOf`, `BudgetSettings.tsx:ERRORS`, `pages/useAddPerson.ts` |
| `/account` | `DesktopSettings.tsx:DesktopAccount` (account sections only) | `pages/Account.tsx` | `Account.tsx:ChangeEmailForm`/`ChangePasswordForm`/`DeleteAccountForm`/`MainGroupCard` |
| `/g/:id/insights/category/:cat`, `…/trip/:trip` | `desktop/insights/DrillDownRedirect.tsx` → the dashboard with `?panel=` | `pages/InsightsCategory.tsx`, `InsightsTrip.tsx` | `InsightsPanel.tsx:panelParam` |
| `/login`, `/join/:token`, `/forgot`, `/reset/…`, `/verify/…`, `/confirm-email/…`, `/sign-up/…` | `desktop/AuthFrame.tsx` around the unchanged page | the same pages | — |

Rules these screens add:

- **Every route is listed.** `desktop/routeList.ts:DESKTOP_ROUTES` names each `App.tsx` path with the
  `data-desktop-screen` marker it must show at 1440 px, or where it redirects; `routeList.test.ts`
  fails on a path missing from it and `e2e/desktop-routes.spec.ts` opens them all. Every desktop
  screen root carries `data-desktop-screen="<name>"`.
- **Settings is one screen with a section list** (`?section=<key>`; unknown key → the first). Group
  sections inside a group, account sections with a profile, Budgets in the main group only. A
  section's table edits inline with the phone's request body; deletes confirm in a `Dialog`.
- **The groups overview never sums across groups**: each balance is in its group's currency, from
  the list API (`my_net_cents`, computed per request). A solo group shows "—", not "settled up".
- **Search marks are display only** (`lib/highlight.ts`): the folded match per character; a row the
  server matched through notes, the shop key, or a letter `unaccent` maps differently (ø, æ, ß)
  shows unmarked text, never a mark on the wrong letters.
- **Public pages** sit in a centred `--auth-width` (440 px) column; the pages themselves are the
  phone's. `/privacy` and `/terms` (084) are text to read: a centred column of 672 px.
- After a desktop drill-down redirect the URL is the dashboard's (`insights?…&panel=…`); a resize to
  the phone shows the Insights page of that period without the drill-down, with the same numbers.

## Checklist for a desktop screen (053–055)

0. Add the route to `desktop/routeList.ts` and the marker `data-desktop-screen` to the screen root.

1. Separate component under `frontend/src/desktop/`; the phone page is not edited for layout.
2. Data hooks, API calls and rules shared with the phone page (move them into a hook if needed).
3. Tables via `DataTable`, edits via `EditableCell`/`SidePanel`, confirmations via `Dialog`.
4. Load, failure and empty states (038); the `load-states` guard scans `desktop/` too.
5. Keyboard: Tab order, Esc, Enter; no shortcut steals a typed letter.
6. Screenshots light and dark at 1440×900 in `docs/screenshots/<id>/`; phone e2e unchanged.

## People in Insights (063)

- Tabs `Overview | Compare people` sit under the page header, then the person filter
  (`Everyone | <name> …`, a list above three people) and `Spent | Paid`. Who, which measure, the tab
  and the scope are in the URL, because person ids mean members in a group and profiles in Home.
- A person's colour is `--person-N` by their `color_slot`, never by rank or position, the same in every
  chart and in both layouts. A name or legend is always shown: slots repeat above eight people, and
  only slots 1–3 are apart for colour-blind readers in every combination
  (`guard/person-colors.test.ts`).
- No money or danger colour, arrow or judging word compares people: "Ann 120.00 more than Bea",
  "The same for both".
- Every amount in Compare people links to the expense list with that total.

## Year in review (065)

- `desktop/screens/DesktopYearReview.tsx`: header (scope, year, Share), the year in one band, months full
  width, then two columns. Share opens a SidePanel. The phone is one column with a Sheet.
- Page, image (`lib/reviewImage.ts`) and print view (`components/ReviewPrint.tsx`) all draw the model of
  `lib/yearReview.ts:reviewModel`. Hidden amounts are left out there, once. Never format an amount in the
  components: it would escape the choice.
- Print: `styles/print.css` applies only while `.review-print` is mounted. Paper is narrower than 1024 px, so
  the print view holds the layout (`useHoldLayout`), or the swap would unmount it. Ctrl+P with a panel open prints the
  desktop page with the panel (088).
- Dark tokens are `screen` only: paper always gets the light values.

## Found and tracked payments (066)

On Recurring, two tables above the rules: "Found in your expenses" and "Tracked", each shown only when it has
rows; without any, the page is as before. In the Actions column the suggested answer comes first and is the only
filled button, with its reason under it. A tracked row carries its notes (price change, "Not seen since …",
"Counted as your recurring rule …") under the name; a stopped one has "—" for Next and Per year. "Create recurring
rule" opens the normal rule SidePanel, filled in; "Stop tracking" asks in a Dialog. "Not recurring" is a closed list
under the rules.

## Adding an expense (069)

- The panel starts with the one-line field, how it was read, the chips and the "who and how" buttons
  (`components/QuickAdd.tsx`, the same parts as the phone sheet). Every other field stays visible below, filled in from the line.
- The "Saved … Undo" notice is inside the panel while it is open, at the bottom of the window otherwise. Its 10 seconds run on
  when it moves.
- "Add again" in an expense's panel asks the shell to open its add panel (`desktop/addAgain.ts`), in the expense's own group.

## Export (072)

"Export" stands in the header of Expenses, "Export table" on Compare people (right of the switches) and in the header of Year in review, left of Share. All
three are `components/ExportButton.tsx`, the phone's component too: it opens the SidePanel here and a Sheet there. The desktop always downloads; only the phone
offers the share sheet. A refusal is said in the panel under the button. The panel's first line is the count and total of the list as it is filtered.

## Without a connection (073)

One line on top of the page says that there is no connection. "Waiting to send" stands between the header and the filters of Expenses, as a list and not as table rows: its rows have no id, sort or
selection yet. Clicking one opens the SidePanel "Waiting expense", the add panel with all fields and Delete. The groups page has one button for the waiting expenses of all groups. Both layouts use
`components/Waiting.tsx` and `components/Offline.tsx`. What needs the server is off and says "This needs internet" beside its button.
