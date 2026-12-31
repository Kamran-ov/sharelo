# Security and speed check (ticket 067, December 2026)

Run on a local copy of `develop` at `cbd779f`: probes through the test client, the production settings under gunicorn
with the built app, and a seeded database. Never against the live address.

## What was checked, and what keeps checking it

| Area | How it is checked now |
|---|---|
| Every endpoint × signed out, guest, member of another group, member, and four kinds of former member | `tests/test_api_access.py` (the tables; a route without a row fails), `tests/test_api_former_members.py` |
| No answer to an outsider or former member holds a word from the group | same file, marker words on every route |
| Ids of another group in a body or query | `tests/test_api_foreign_ids.py`; the fields come from the API schema, a new one without a row fails |
| Sign-in, reset, links, what a new password ends | `tests/test_sign_in_limits.py` |
| Uploads: size, rows, columns, zip bombs, long cells, memory | `tests/test_file_limits.py`, `tests/test_security_headers.py` |
| Headers, logs, production settings | `tests/test_security_headers.py`, `e2e/security.spec.ts` |
| What stays in the browser (073, ADR 030) | `e2e/offline.spec.ts` and `desktop-offline.spec.ts` search every browser storage for marker words after signing out, as a member, as a guest, after deleting the account, and with an answer still on its way; `frontend/guard/saved-reads.test.ts`: a new GET address without a decision fails |
| Formula cells in exports | `tests/test_spreadsheet_cells.py`: a CSV or XLSX writer without `safe_cell` fails; `tests/test_exports.py`: formula-like names and texts in real files (072) |
| Queries that grow with rows | `tests/test_query_counts.py` |
| Dependencies | `pip-audit -r backend/requirements.txt`, `npm audit` in `frontend/` (by hand) |

## Findings

| # | Severity | Finding | Done |
|---|---|---|---|
| 1 | High | Registering somebody's address in advance kept password and session alive after the owner signed in with Google | fixed, ADR 024 |
| 2 | High | `/admin/login/` had no attempt limit | fixed: the app's own limits |
| 3 | High | `/api/docs/` ran CDN scripts on the app's origin | fixed: development only |
| 4 | High | A share link could never be replaced | fixed: "Replace link" |
| 5 | High | A 25 KB XLSX took over 600 MB of memory | fixed: refused at the first row, 9 MB above the worker's own 88 MB (see Speed) |
| 6 | Medium | A change-email link outlived a password reset | fixed |
| 7 | Medium | Phones of ended sessions kept getting pushes | fixed |
| 8 | Medium | A released guest id in a session still opened the group | fixed: one check |
| 9 | Medium | The time of sign-in and reset told whether an address has an account | fixed |
| 10 | Medium | No attempt limit per account; IPv6 visitors had endless addresses | fixed. **Left:** the count per visitor is per worker and forgotten at a deploy |
| 11 | Medium | Join and claim had no limit | fixed: 30 a minute |
| 12 | Medium | No Content-Security-Policy | fixed |
| 13 | Medium | A 500 left no trace in the production log; without a Brevo key, reset links were printed there | fixed |
| 14 | Medium | Django 5.2.19: 7 known problems; react-router 6: open redirect and slow patterns | updated: 5.2.20 and 7.18.8. `npm audit --omit=dev`: 0 |
| 15 | Low | A CSV cell over 128 KB answered 500; no row or column limit | fixed: 20,000 × 200 |
| 16 | Low | Move to Home told which profile numbers exist | fixed |
| 17 | Low | API answers had no `Cache-Control` | fixed: `no-store` |
| 18 | Low | No limit on a multipart body before it was written to disk | fixed: 5 MiB |
| 19 | Low | Sign-up says that an address is taken (needs a share link or open sign-up) | fixed with email on: ticket 075, ADR 033. A server without email still says it (Kamran's decision) |
| 20 | Low | npm findings in build and test tools, never shipped | what `npm audit fix` could; **rest left**, draft ticket 074 |
| 21 | Low | The app container runs as root | **left**: it shares its image with `cron`, which writes to root-owned backup folders |
| 22 | High | A person who joined through a leaked link could never be removed | fixed: "End access", ADR 025. What it left (new splits, rules, undo, leaving): ticket 076, ADR 032. Undo closes the person's old guest sessions |
| 23 | Low | A rule, shop rule or default split could be saved with a share for somebody outside the group, and then failed on every use. Found by the new id test | fixed in `split_for_preset` |

Nothing that is left lets somebody read or change another person's data.

**Ticket 070** added the first uploaded files that are kept. `tests/test_receipts_private.py` asks for a receipt's full address
signed out, as an outsider and as every kind of former member. The limits and their reasons are in `docs/adr/028-receipt-files.md`.

## Demo (ticket 085)

| Area | How it is checked now |
|---|---|
| A demo reaches nothing outside | `tests/test_demo_access.py`: every route of the two tables above with real ids, and against another demo |
| The next request on the same connection | `tests/test_demo_rules.py`: after an answer, a refusal, an exception, a stream and a lost connection |
| Every route is decided, every refusal says so and sends nothing | `tests/test_demo_rules.py`; a route without a decision is refused and fails a test |
| Nothing left, nothing in backups or numbers | `tests/test_demo_end.py`, `tests/test_demo_backups.py`, `tests/test_demo_rules.py` |
| Search engines keep three pages only | `tests/test_landing_page.py` |

## Strangers (ticket 084)

| Area | How it is checked now |
|---|---|
| The operator's pages and buttons | `tests/test_operator_page.py`: signed out, member and staff are refused, a button needs the CSRF token, and no text or amount of any group is in any answer |
| Accounts deleted by themselves | `tests/test_clean_up.py`: one run over 26 kinds of account deletes exactly one |
| One account cannot fill the disk | `tests/test_limits.py`; a new way to create groups, people, expenses, receipts or imports fails a guard |
| A blocked account | `tests/test_unconfirmed_and_blocked.py` |
| The privacy page is true | `tests/test_privacy_page.py`: a new table or outgoing address needs a sentence |

Known and accepted: settlements, rules and categories have no limit of their own, and there is no limit on requests. A block is for the account, not the person.

## Payment details (ticket 083)

`test_payment_details_are_in_no_answer_for_somebody_who_does_not_owe` calls every route of both access tables as nine kinds of people and searches the answers, unpacked files included, for the details of one person. A new route joins by its row in
the tables. A source guard lists the modules that may read the table. Changing them: `test_changing_the_iban_needs_the_password_and_sends_one_mail`. Known and accepted: any member can make up a debt and then see the details (ADR 038).

## Speed

Through gunicorn (2 workers) on the test machine (4 cores), median of 3 requests in ms. 40 groups, 10,000 expenses over
five years, 1,000 bank rows. **A**: Home has 5,000 expenses, 39 linked trips share the rest. **B**: all 10,000 in Home.
Three samples a page, so these numbers show the size and not small differences; the next table does that.

| | A before | A after | B before | B after |
|---|---|---|---|---|
| Groups list | 60 | 70 | 128 | 189 |
| Expenses, first page | 41 | 47 | 40 | 46 |
| Expenses, by payer | 176 | 251 | 147 | 156 |
| Home expenses | 168 | 275 | 156 | 198 |
| Balances, 2 people | 64 | 58 | 54 | 50 |
| Balances, 5 people | 67 | 43 | 41 | 30 |
| Insights, group | 26 | 29 | 22 | 25 |
| Insights Home, 5 years | 309 | 273 | 137 | 139 |
| Compare people, group | 53 | 56 | 72 | 60 |
| Compare people, Home | 330 | 334 | 288 | 284 |
| Compare, Home, 5 years | 646 | 620 | 451 | 510 |
| Year in review, Home | 845 | 722 | 540 | 579 |
| Bank review, 1,000 rows | 715 | 640 | 683 | 736 |
| Account export | 1,803 | 1,768 | 1,539 | 1,661 |
| **Import 1,000 bank rows** (two requests of 500) | 21,720 | 14,832 | 21,389 | 15,570 |

**Did anything get slower?** No. Both versions served at the same time from one database, requests strictly alternating, 15 of
each: median (lowest-highest) in ms, and queries.

| | A before | A after | B before | B after | Queries A | Queries B |
|---|---|---|---|---|---|---|
| Groups list | 62 (57-85) | 65 (55-76) | 140 (131-190) | 137 (131-155) | 13 → 13 | 13 → 13 |
| Expenses, by payer | 192 (168-265) | 190 (179-247) | 159 (147-182) | 150 (146-208) | 11 → 11 | 11 → 11 |
| Home expenses | 171 (164-275) | 172 (163-235) | 184 (155-280) | 195 (159-290) | 14 → 14 | 12 → 12 |
| Compare, Home, 5 years | 586 (532-652) | 590 (534-665) | 553 (484-619) | 565 (478-677) | 94 → 94 | 90 → 90 |
| Year in review, Home | 725 (658-775) | 727 (683-819) | 588 (540-666) | 585 (556-683) | 193 → 193 | 186 → 186 |
| Bank review, 1,000 rows | 640 (623-778) | 643 (571-807) | 737 (686-892) | 714 (679-906) | 27 → 27 | 27 → 27 |

- Every page answers in under 1 s, and none asks the database more often when there are more expenses or bank rows.
- **Balances** asked again for every member (35 queries for 5 people); now the number is constant.
- **Bank import of many rows** is above 1 s and stays so: each row is its own transaction, on purpose (ADR 009, 040). It
  needs under 20 queries a row instead of 30 and about 30 % less time. The plan hoped for half; what remains is spread
  over the work each row needs. The page sends at most 500 rows at a time, far below the 100 s after which Cloudflare cuts.
- **Home** makes 1-5 queries per linked group (94 for 40 groups, about 300 ms). Left.
- **Account export** is a streamed download, under 2 s for 10,000 expenses. Left.
- **Export of a list (072)**, 10,000 expenses of Home and 8 trips, over HTTP: XLSX 4.5 s, CSV 2.1 s; two XLSX at once 8.5 s each. A worker grew from 94 to
  176 MB for one and to 257 MB for two at once. That is why one file holds at most 20,000 expenses.
- Memory of the worker that reads a file (88 MB before it): the 25 KB file **619 → 97 MB**; the largest allowed table,
  20,000 rows with a cell in column 200, 133 → 132 MB.
