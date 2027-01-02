# API (accounts)

All routes are under `/api/`, session-cookie authenticated. Errors are always `{code, detail}`.

| Route | Body | Result |
|---|---|---|
| `GET /api/me` | — | `{authenticated, profile: {id, display_name, email, main_group_id, email_verified, has_password, google_linked} \| null, guest_memberships: [member_id], guest_refused: [{member_id, group_id, code}], google_enabled, registration_open, can_register, email_enabled, version: {commit, deployed_at}}`; `email_enabled` = `BREVO_API_KEY` is set (false: emails only reach the server log, and the "Check your inbox" screen says so); `registration_open` is the `REGISTRATION_OPEN` switch, `can_register` whether this session may create an account (switch open, or the session opened a share link of an existing group, or holds a guest member; `accounts/services/access.py:can_register`) — the UI shows "Create account" only when it is true; sets the `csrftoken` cookie; `version` comes from `.release.env` written by `deploy/update.sh` (`null`s on a laptop: "development build"); the auto-deploy health check calls this URL; `guest_refused` is `[]` except on a sign-in response |
| `POST /api/auth/register` | `{email, password, display_name}` | **201**, logs in, returns the `/api/me` body; 403 `registration_closed` when `can_register` is false (checked before the body, so a closed site never says `email_taken`); the session's guest members are attached to the profile (same member id and history; see Guests). **Only without email**: while `email_enabled` is true it answers 400 `sign_up_by_mail` for every address, before it reads the body (075) |
| `POST /api/auth/sign-up` | `{email, display_name}` | 075, ADR 033: **200 `{}`** for a free and a taken address alike. A free one gets a mail with `/sign-up/<token>` (signed, 24 hours; it carries the newest invitation and the guest names of this session), a taken one the mail "This address already has a Sharelo account". Sent after the answer; a failure is logged only. Checked in this order: 403 `registration_closed`; 503 `email_disabled` without email; 400 `invalid_display_name`, `invalid_email`; 429 `throttled` on the 6th in an hour for one address **or** one client address (own budget, kind `signup`) |
| `POST /api/auth/sign-up/confirm` | `{token, password}` | **201** `{me, group_id, join_token}`: creates the account with a verified address, takes over the link's guest names that are still held, signs in. The page opens `group_id` when it is set, else the share link `join_token`, else the groups list. 400 `sign_up_link_invalid` (changed, or older than 24 hours), `email_taken` (link used, or the account was made meanwhile), `weak_password` (the link still works); 403 `registration_closed` when sign-up is closed and the link carries neither a working invitation nor a held guest name |
| `POST /api/auth/login` | `{email, password}` | same |
| `POST /api/auth/google` | `{id_token}` | same (200); 503 `google_disabled` when `GOOGLE_CLIENT_ID` is unset; 403 `registration_closed` only when it would create a new account and `can_register` is false (an existing profile or email account always signs in) |
| Throttle | — | `auth` scope, 10/min per client address: `CF-Connecting-IP` when `TRUST_CF_HEADER=1` (server, behind the tunnel), else `REMOTE_ADDR` (`sharelo/net.py:client_ip`) |
| `POST /api/auth/password-reset` | `{email}` | always **200 `{}`** — known, unknown, inactive or malformed address alike (never reveals an account); a known active account gets one mail with `/reset/<uid>/<token>` (Django's token, valid 1 hour, single use: it hashes the password and `last_login`, so a sign-in after the mail also voids it); the mail is sent after the answer (067), a send failure is logged, still 200; finishing the reset also verifies the address and ends the account's push devices and older change-email links; 429 `throttled` on the 6th request in an hour for one address **or** one client address |
| `POST /api/auth/password-reset/confirm` | `{uid, token, new_password}` | sets the password (normal validators, 400 `weak_password`), signs this session in and returns the `/api/me` body; every other session of the user ends on its next request (session auth hash); 400 `reset_link_invalid` for a bad uid, a used, tampered or >1 h old token |
| `POST /api/auth/verify-email/send` | — | signed-in profile only (else 401 `not_authenticated`): mails `/verify/<token>` (signed, 7 days since 084); 400 `already_verified`; 502 `email_send_failed`; 429 on the 6th in an hour. Register sends the same mail once (recorded, never refused, a failure does not fail the sign-up) |
| `POST /api/auth/verify-email/confirm` | `{token}` | no sign-in needed (the link may open on another device): `{email_verified: true}`; idempotent (a second confirm keeps the first time); 400 `verify_link_invalid` when tampered, older than 7 days, or the account's email changed. Google sign-in also marks the email verified (only the address Google vouched for) |
| `POST /api/auth/logout` | — | releases every guest member the session holds (their names become claimable from the link again), then clears the session |

## Health and `/api/me` additions (ticket 044)

- `GET /api/health` → `{"ok": true}`; touches nothing. `GET /api/health?db=1` → `{"ok": true,
  "db": true}`, or **503** `{"ok": false, "db": false}` when Postgres cannot be queried. Both are
  answered before host validation, the https redirect and sessions; other methods → 405. Not in
  the OpenAPI schema (middleware, `sharelo/health.py`).
- `/api/me` gains `time_zone` (IANA name, the server's `TIME_ZONE`, `Europe/Rome` in
  production): the frontend shows the date of every server timestamp (`last_run_at`,
  `last_used_at`) in this zone (`lib/dates.ts:dateInZone`), never the phone's and never UTC.

## Limits, confirmed addresses and the server's facts (ticket 084, ADR 039)

- `GET /api/about/` (public, no query): `{operator_name, operator_contact, hosting, backup_days, backup_remote_days, receipt_days, demo_enabled,
  behind_cloudflare, email_enabled, push_enabled, google_enabled, limits: {groups, group_members, expenses_per_day, import_rows,
  receipt_mb}}`, and since 090 `operator_address`, `operator_register` (company number; both optional). `null` = the operator did not enter it; `backup_remote_days: null` = backups do not leave the server.
- Limits per account; `data: {limit}`:

| Code | Status | Where |
|---|---|---|
| `limit_expenses` | **429** | `POST groups/{id}/expenses/`, after the look-up of `client_id`, so a repeat is still 200. The app keeps the expense and asks again once an hour |
| `limit_groups` | 409 | `POST groups/`, a Splitwise import into a new group |
| `limit_members` | 409 | joining, adding a name, imports that add people |
| `limit_import_rows` | 409 | `POST …/bank-imports/`, `splitwise-csv/import`, `splitwise/import/`; the Splitwise previews say it as `refusal_code`. Nothing is written |
| `limit_receipts` | 409 | `POST …/receipts/` |

- `/api/me` `profile.must_confirm`: this server sends mail, the address was never confirmed, and the account is not one without limits.
  Then 403 `email_not_confirmed` for: `share-link`, `restore-access`, receipts, `account/email`, `PATCH account/payment-details`, and an
  import that adds an account. `GET groups/{id}/` has `can_invite: false` and `share_token: null`.
- 403 `account_blocked` from `auth/login` and `auth/google`, only after the right password or a valid Google token.
- `auth/register` and a new account through `auth/google` answer 429 `throttled` after 5 in an hour for one visitor.
- `registration_open` is false while the operator has closed sign-up on `/admin/accounts/`.

## The demo (ticket 085, ADR 040)

The whole API again under `/demo/api/…`, inside the visitor's own demo. The cookie `sharelo_demo` (`Path=/demo`, 24 hours) says which one; the sign-in cookie means nothing there.

- `POST /demo/api/demo/start` (CSRF token, no body) → 200 `{group_id, ends_at}` and the cookie. With the cookie of a running demo it answers with that one. 429 `demo_full` at the limit, 404 `demo_closed` when switched off. Without `/demo` in front: 404.
- Any other address without a running demo: 410 `demo_ended`.
- 403 `demo_blocked` with one sentence for what a demo cannot do; the table is `sharelo/demo/rules.py`. A group outside the demo is 404 first.
- `GET me` has `demo: {ends_at}` there and `null` (or nothing) everywhere else; `can_register` is the real server's. `share_token` is always null, `can_invite` false.

## Account (ticket 043)

The signed-in person's own account. Profile only: anonymous and guest sessions get 401
`not_authenticated` (except the email-change confirm, which needs no session). The POSTs that
check a password carry the `auth` throttle. Rules live in `accounts/services/account.py` and
`export.py`; deletion decisions in `docs/adr/012-account-deletion.md`.

| Route | Body | Answer |
|---|---|---|
| `POST account/email` | `{new_email, password}` | **200 `{}`**; mails a link `/confirm-email/<token>` to the NEW address (signed, 1 hour). If the new address already has an account, that inbox gets "This address already has a Sharelo account" instead and the answer is the same 200. 400 `google_account` (no usable password: the email follows Google), `invalid_email`, `email_unchanged`, `wrong_password`; 429 `throttled` (its own 5/hour budget per address and per client address, kind `change`); 502 `email_send_failed` |
| `POST auth/email-change/confirm` | `{token}` | **200 `{email}`**: username and email become the new address, `email_verified` true; the OLD address gets a notice (a failed notice never undoes the change). Not idempotent: 400 `email_change_link_invalid` when tampered, older than 1 hour, already used, or any other change applied since (the link carries `Profile.email_changed_at`); 400 `email_taken` when the address got its own account meanwhile. Pending reset and verify links of the old address stop working |
| `POST account/password` | `{current_password, new_password}` | **200 `{}`**; this session stays signed in, every other session ends; 400 `wrong_password`, `weak_password`, `no_password` (Google-only account: use Forgot password to add one). "New password twice" is checked in the form only |
| `GET account/export` | — | `application/zip` attachment `sharelo-export-<Rome date>.zip` (070), streamed. It holds the receipts of the exported expenses as `receipts/<expense id>-<n>.jpg` or `.pdf` (each expense lists `receipts: [{kind, file}]`, `file` null when it is lost), and `sharelo-export.json`: `{format: "sharelo-export/2", exported_at, profile: {display_name, email, created_at, email_verified, main_group_id, notifications}, groups: [{id, name, currency, created_at, is_main, my_member_id, members: [{id, display_name}], expenses, settlements, recurring_rules, budgets}]}`. Groups = those with a member holding my profile. Expenses: live ones where my member pays or has a split (payers/splits listed, money in integer cents, `rate_used` a string or null, `category` "Parent › Child"); settlements from or to my member; rules I pay or have a share in; every live budget of the group. Never another person's email, share tokens or device data |
| `GET account/delete` | — | `{solo_groups: [{id, name, expense_count}], shared_group_count}`; solo = exactly one member (036), so a group with me and a placeholder is shared |
| `POST account/delete` | `{confirm: "delete", password? \| id_token?, solo_group_ids}` | **200** with the signed-out `/api/me` body. In one transaction: my solo groups are hard-deleted with all their rows; my members everywhere else keep their name, payers, splits and settlements and become guests nobody can claim; my pending bank rows become `skipped`; my sessions, devices, links and notification claims go; the user row is deleted (the address can register again, empty). 400 `confirm_mismatch` (not "delete", case and spaces ignored), `wrong_password`, `google_reauth_required` (Google-only account without `id_token`), `google_mismatch` (token of another Google account); 401 `google_invalid`; 409 `delete_preview_stale` when `solo_group_ids` is not exactly the current solo set |

## Error codes

| Code | Status |
|---|---|
| `email_taken`, `invalid_email`, `invalid_display_name`, `weak_password`, `google_conflict`, `invalid_request`, `reset_link_invalid`, `verify_link_invalid`, `already_verified`, `invalid_range`, `invalid_source`, `invalid_member`, `solo_group`, `solo_group_no_split`, `invalid_parameter`, `wrong_password`, `email_unchanged`, `google_account`, `no_password`, `email_change_link_invalid`, `confirm_mismatch`, `google_reauth_required`, `google_mismatch` | 400 |
| `invalid_credentials`, `google_invalid`, `not_authenticated` | 401 |
| `csrf_failed`, `forbidden` | 403 |
| `not_found` | 404 (also what a non-member gets for a group: existence is not revealed) |
| `conflict`, `client_id_used` (073), `budget_exists`, `duplicate_rule`, `member_already_claimed`, `import_conflict`, `delete_preview_stale` | 409 (`conflict`: two writers raced; try again) |
| `throttled` | 429 |
| `email_send_failed` | 502 |
| `google_disabled` | 503 |

### Bad parameters (ticket 038)

Every query value is parsed by `sharelo/params.py` and refused with 400 and a detail that
names the parameter (`category='²': expected an integer`). Integers are ASCII digits in the
Postgres `integer` range (also for JSON integers in bodies), dates are `YYYY-MM-DD` in years
1900–2999, months `YYYY-MM`. An `/api/` path no route matches (a non-numeric id) is a JSON
404 `not_found`. A unique-constraint race is 409 `conflict`; a value the database cannot store
is 400 `invalid_parameter`; every other database error stays a 500 (ADR 008).

## CSRF

Every POST needs the token: read the `csrftoken` cookie (set by `GET /api/me`) and send it as
`X-CSRFToken`. DRF exempts its views from the CSRF middleware, so the anonymous auth views
re-apply `csrf_protect` (`accounts/api/csrf.py`); new anonymous POST views must derive from
`CsrfProtectedAPIView`.

## Throttle

Everything that signs in or checks a password shares one bucket, `/admin/login/` included: 10 per minute per
visitor (`sharelo/net.py:client_ip`; an IPv6 address counts as its /64), signed in or not. Looking at, joining
and claiming through a share link share another one: 30 per minute. `X-Forwarded-For` is ignored
(`NUM_PROXIES = 0`). These counters live in the per-process cache, so the real limit is per worker.

**Per account (067):** 20 wrong passwords an hour for one address, in Postgres, wherever they come from; then 429
`throttled` even for the right password, for an address without an account too. Google and password reset
keep working (ADR 024).

Reset, verification and sign-up mails have their own limit on top (tickets 028, 075): 5 per hour per address
and per client address, one budget each for `reset`, `verify` and `signup`, counted in Postgres
(`accounts.EmailRequest`, rows kept one hour, the address stored as an HMAC) so that
every gunicorn worker sees the same count and a deploy does not reset it
(`accounts/services/email_limits.py`).

## Local development

The Vite dev server proxies `/api` to `localhost:8000` with `changeOrigin: false`, so the browser's
`Origin` equals the `Host` Django sees. That `Host` (`localhost:5173`) must pass `ALLOWED_HOSTS`;
the default does, and an env-driven value must keep `localhost`. With `changeOrigin: true`, set
`CSRF_TRUSTED_ORIGINS=http://localhost:5173`.

## Guests

`request.session["guest_member_ids"]` holds the member ids a guest holds. Use
`accounts.services.access.member_for` / `require_member` (404 for non-members) in every group endpoint, and
`guest_ids(request)` for the ids: a name that was released, adopted or ended opens nothing (067).

Claim state of a member (017), derived from two columns: **joined** = has a profile; **guest** = no profile,
`guest_claimed_at` set; **unclaimed** = neither (only "Add person" creates these); **ended** = `access_ended_at` set (067, ADR 025). `guest_claimed_at` is set
whenever anyone takes a member, profiles included, so a deleted profile (`SET_NULL`) leaves a guest, never a
claimable name.

On register / login / Google sign-in, `ledger.services.groups.adopt_guest_members` gives each guest member the
session holds to the profile. Where the profile already has a member in that group the guest is kept as it is
(still in the session) and reported in `guest_refused` with code `profile_already_in_group`; the sign-in itself
succeeds. A profile without a main group gets no `GroupLink` (006 rule) and the group does not become main.

## Limits of a request (067)

A body over 5 MiB is 413 `file_too_large` before it is read. A CSV or XLSX has at most 20,000 rows and 200 columns, else 400
`file_too_large`. Every answer carries a Content-Security-Policy, and API answers `Cache-Control: no-store`.

# API (ledger)

Interactive docs at `/api/docs/` with `DEBUG=1` only (067: they run scripts from a CDN), else 404; the OpenAPI schema is `GET /api/schema/` and is committed as
`frontend/src/api/schema.json` (`make schema` rewrites it, `test_committed_schema_equals_generated`
fails when it is stale). Errors are `{code, detail}`; ledger codes are 400, `not_found` is 404.

Every `groups/{id}/...` view derives from `GroupScopedView` (`ledger/api/access.py`): a missing group
and a non-member both get the same 404 body, a guest session of that group is a member. All writes
need the CSRF token (see above), guests included.

| Path | Methods | Notes |
|---|---|---|
| `groups/` | GET, POST | GET rows: `id, name, currency, is_main, link_active` (`null` for the main group and guest sessions), and since 055 the overview columns `member_count`, `my_net_cents` (the session's own member's net in the group currency, + is owed / − owes; `balances.nets_for_members`, the same four sums as `net_balances`, 4 queries for any number of groups; 0 in a solo group) and `last_activity` (latest `date` of a live expense or live settlement, `null` when none) — all computed per request, never stored. Since 056 also `kind` (`home` \| `trip` \| `other`, stored), `first_date`/`last_date` (live expense span, `null` when none), `years` (years with a live expense, ascending), `settled` (every member's net in the group is 0), `has_my_personal` (a live `personal` expense of the session's member), `hidden_for_me` (§ Groups list below) and `section` (`main` \| `active` \| `settled` \| `hidden`, the one rule in `services/group_list.py`); a constant number of queries for any number of groups; POST `{name, currency, as_main?, kind?, trip?}` (`kind` and `trip` since 091: § Trips); first group is the main group; `as_main: true` when a main group exists → 400 `main_group_exists` |
| `groups/{id}/` | GET, PATCH | members (with `profile_id`, `is_guest`, `status`: `joined` \| `guest` \| `unclaimed`), `my_member_id`, `is_main`, `link_active`, `share_token`, `kind`. PATCH `{kind}` (056): profiles only (guest → 401), unknown value → 400 `invalid_kind`; answers the detail |
| `groups/{id}/hide` | POST | `{hidden}` → `{hidden}` (056): this person's own list only; profiles only (guest → 401); the caller's main group → 400 `main_group_hidden`; hiding a group that is not settled → 400 `group_not_settled`; unhiding is always allowed |
| `groups/{id}/members/` | POST | `{display_name}` → 201 member row (`status: unclaimed`); any member, guests included; `name_taken`, `invalid_display_name` |
| `groups/{id}/share-link` | POST | no body → `{share_token}`: a new link, the old one is 404 at once; an account is needed (067) |
| `groups/{id}/members/{m}/end-access` | POST | no body → group detail; the person stops seeing the group at once, name and money stay, the share link is replaced (067, ADR 025). 403 `joined_earlier`, 400 `own_access`, 409 `no_access_to_end` (a placeholder, or already ended; a deleted account's name looks like a guest and is accepted). `members[].can_end_access` says where it is allowed |
| `groups/{id}/members/{m}/restore-access` | POST | no body → group detail; undoes the end (076, ADR 032): the name is `unclaimed` again and can be taken through the share link, with its old balance. Any member with an account (guest → 401). 409 `access_not_ended`. `members[].can_restore_access` says where it is offered |
| `groups/{id}/leave` | POST | `{accept_open_balance?}` → `{left: true}`; the caller's own access ends, guests too; the share link stays (076). 409 `open_balance` with `data.net_cents` (+ is owed, − owes) without the flag; 409 `last_account` when nobody else has an account |
| `groups/{id}/link` | POST | `{active}`; profiles only (guest → 401) |
| `groups/{id}/make-main` | POST | no body → `{main_group_id}`; ticket 051, ADR 016. Profiles only (guest session → 401 `not_authenticated`), non-member → 404; a session whose only member here is a guest → 400 `member_not_in_group`. Already the main group → nothing written, same 200. Changes only the caller's `main_group` and links: no main group yet → every other group of the caller is linked to it; otherwise every link of the caller (active or not, flag kept) moves to the new main group, and the link from the new main group is turned around into an active link from the old one. Other people's Home never changes. Budgets stay with their group: after a change the caller sees the new main group's budgets |
| `join/{token}/` | GET, POST | GET is public, sets the CSRF cookie and records the group in the session as an invite to register (`invite_tokens`, last 20; a replaced link invites nobody), returns `group_name, currency, member_names, unclaimed_members: [{id, display_name}]`; POST `{display_name}` ("I'm new"); a guest who joins again gets the same member |
| `join/{token}/claim` | POST | `{member_id}` → `{group_id, member_id}`; takes an unclaimed member: with a profile the member gets it (and the 006 link rule), otherwise the session holds it as a guest. 400 `member_already_claimed`, `profile_already_in_group`, `already_in_group` (the session already holds a member of this group); 404 unknown token or member of another group |
| `categories/` | GET | two-level tree |
| `groups/{id}/category-defaults/` | GET, PUT | PUT replaces the whole set: `{"<category id>": {preset, params}}`; `half` is stored and returned as `equal`; the OpenAPI schema declares this object (it said "array" before 039) |
| `groups/{id}/expenses/` | GET, POST | list: `from`, `to`, `category` (id or parent id), `member`, `merchant` (031, see Analytics › Subscriptions and top shops), `page`; 50 per page, newest first; a page past the end is 404; the page carries `month_totals` (`"YYYY-MM"` → cents, `amount_cents` summed over the whole filtered set for the months on the page, `personal` rows included, computed by `services.expenses.month_totals`); every expense row carries `recurring_rule` (the rule id for an expense a recurring rule created, else `null`) |
| `groups/{id}/expenses/{e}/receipts/` | POST | (070, ADR 028) multipart `file` (one photo or PDF) and `upload_id` (a UUID made on the device for this file). 201 `{id, kind: photo or pdf, bytes, width, height}`; 200 with the stored one when this expense has a live receipt with that `upload_id`. The file may have 10,485,760 bytes and the whole body 10,551,296, else 413 `file_too_large`. 400 `file_type_not_supported` (by content), `file_damaged`, `image_too_large` (50 megapixels for JPEG, 16 for PNG and WebP); 409 `too_many_receipts` (5); 507 `storage_full` |
| `groups/{id}/expenses/{e}/receipts/{uuid}/` | GET, DELETE | the file: `image/jpeg`, or `application/pdf`, always as an attachment. `size=preview` (photos only); `download=1` gives a photo a name. 404 for everybody who cannot see the expense, and for a deleted expense; 404 `receipt_file_missing` when only the file is gone. DELETE hides it (204); it is erased 30 days later |
| `groups/{id}/descriptions/` | GET | what each description was last filed as (069, ADR 027): `[{description, category, split: {preset, params} or null, payer, last_date}]`, newest use first, one row per shop key, at most 200, read from the group's live expenses. `?text=` → the 0 or 1 row of that text's key, however old; without an expense the bank memory (030) answers, with `payer` and `last_date` null. `category` null: this person's pickers do not offer it. `split` null: only exact cents would repeat it. Presets are in service form (`equal`, `personal`, `full_for_other` always with `other_id`, `percentage` with `basis_points`, `shares`). Blank or over 300 characters → 400 `invalid_parameter` |
| `groups/{id}/rate/` | GET | `?currency=USD&date=YYYY-MM-DD` → `{currency, date, rate, source}` (group units per 1 foreign unit, string; `source` of the expense currency's rate: `ecb`, `secondary`, `manual` or `fixed`, 049); 400 `no_rate` when there is none within 7 days; 400 `invalid_request` for the group's own currency; preview only, the POST stays the authority |
| `groups/{id}/expenses/{eid}/` | PATCH, DELETE | DELETE is soft and idempotent (204) |
| `groups/{id}/balances/` | GET | `nets`, `transfers` (`from_member` pays `to_member`; each carries `to_profile`, the creditor's profile id or null for a guest, and `can_move_to_home`, a display hint that is true only for the debtor's own session when the group is not their main group, both members have profiles, both profiles share that main group and the currencies match; `move-to-home` stays the authority), per-member `paid/owed_share/net`; all figures of one answer are from the same moment, also while somebody saves (078, ADR 031) |
| `groups/{id}/summary/` | GET | the shareable summary (018): `group {id, name}`, `currency`, `total_spent_cents` (every live expense, `personal` included; equals the sum of `owed_share`), `per_member [{member_id, display_name, paid, owed_share, net}]`, `transfers [{from_member, to_member, amount_cents}]` (same as `balances`, without the Move-to-Home hints), `recent_expenses` (last 10 live, `-date, -id`, each `{id, date, description, amount_cents, paid_by: [member_id]}`); built only from `services/summary.py:group_summary`, constant queries, everything from the same moment (078); guests 200, outsiders 404 |
| `groups/{id}/settlements/` | GET, POST | POST `{from_member, to_member, amount_cents, date, notes?}`; rows carry `twin_group_name` (group of the twin row, null without a twin) and `is_home_side` (true for the Home row of a Move to Home pair); the badge reads "<trip>: moved to Home" with the trip = `twin_group_name` on the Home side, else the group's own name |
| `groups/{id}/settlements/{sid}/` | DELETE | soft delete (204); a row with a `twin` → 400 `twin_settlement`; another group's id → 404 |
| `groups/{id}/move-to-home` | POST | `{to_profile, amount_cents, date}`; the main group → 400 `not_a_sub_group` |
| `groups/{id}/recurring/` | GET, POST | rule fields use the model's `split_type` + `split_params` (service form); POST takes one of `from_suggestion`, `from_tracked` (066, see "Found payments") |
| `groups/{id}/subscriptions/` | GET, POST | payments that repeat (066, see "Found payments") |
| `groups/{id}/subscriptions/{id}/dismiss`, `groups/{id}/subscriptions/{id}/` | POST, DELETE | stop tracking / suggest again |
| `groups/{id}/recurring/{rid}/` | PATCH, DELETE | |
| `groups/{id}/recurring/{rid}/pause`, `resume`, `skip` | POST | `skip` on a paused rule is refused: 400 `rule_paused` (resume it first). `resume`, creating a rule and editing a running one: 409 `rule_needs_ended_member` while its payer or split names somebody whose access ended (076). `paused_for` on a rule: whose ended access made the app pause it; `pause` clears it ("keep it paused"). The group detail lists these rules as `paused_rules: [{id, description, member, needs_change}]` |
| `groups/{id}/recurring/status/` | GET | `{last_run_at}`: when `run_daily` last ran (ISO datetime), `null` before the first run; same for every group |

## Creating an expense

Body `{description, amount_cents, date, category, payer_member, preset?, params?, notes?}`. Amounts are
JSON integers (cents); `50.0`, `"50"` and `true` are 400. The group's currency is the expense currency.
A foreign expense sends `original_currency` + `original_amount_cents` (and no `amount_cents`): the
amount is converted at that date's rate and `rate_used` (a string, group units per 1 original unit)
is stored. Advanced: `{payers: {member: cents}, splits: {member: cents}, split_type, amount_cents}`;
combining it with `preset` is 400 `invalid_request`.

| `preset` | `params` | Stored `split_type` |
|---|---|---|
| `half` | — (exactly two members, else `invalid_params`) | `equal` |
| omitted | the category default of the group, else `equal` | as the default |
| `equal`, `personal` | — | same |
| `full_for_other` | `other_id` (optional with two members) | same |
| `percentage` | `percent_payer` (integer 0–100, two members) or `basis_points {member: bp}` | same |
| `exact` | `cents {member: cents}` | same |
| `shares` | `shares {member: n}` | same |

### Who it is split between (ticket 076, ADR 032)

`half`, `equal`, `percent_payer` and an unnamed `full_for_other` are between the members whose access was not ended. `params`, `payer_member` and `payers`/`splits` may name an ended one on purpose, here only: on a bank row or
a shop rule it is 400 `member_not_in_group`. A PATCH splits between those and everybody who is in the expense already.

### Once per id (ticket 073, ADR 030)

`client_id` (optional, a UUID made on the device) makes a POST safe to repeat:

- The same id again in the same group answers **200** with the stored expense, and nothing is written or pushed. The id is looked up before the rest of the body is checked, so this also holds when the
  category or the people have changed since. An expense that was edited meanwhile comes back edited; a deleted one stays deleted.
- An id used in another group: 409 `client_id_used`. Not a UUID: 400. A refused body does not use up its id. PATCH ignores the field.
- `DELETE groups/{id}/expenses/by-client-id/{uuid}/` (uuid in lower case) soft-deletes the expense that id made in this group. 204 also when there is none, or when the id belongs to another group (which
  is then untouched): the device asks this when an answer got lost and the person changed or deleted the expense.

## Changing an expense (PATCH)

An expense keeps its `split_type` but not the preset params, so splits are never guessed.
- Description, category, notes, and `date` on a same-currency expense keep payers and splits.
- A changed `amount_cents` or `payer_member` with `preset` (+`params`) or `payers`+`splits` in the body
  uses the body. Without them it recomputes only when the stored split reproduces from `equal`,
  `personal` or two-member `full_for_other`; otherwise 400 `invalid_request`.
- A `date` change on a foreign expense converts the original amount again at the new date's rate;
  for `percentage`, `exact`, `shares` and advanced expenses that changes the amount, so it is the same
  400 `invalid_request` unless the body carries the splits.
- Original-amount keys not in the body come from the stored expense (039). The stored `rate_used`
  is kept while the original currency and the date are unchanged (it may be an override), so
  `{original_amount_cents}` alone converts at the stored rate; a new `original_currency` or `date`
  looks the rate up again unless `rate_used` is given; `{rate_used}` alone reconverts the stored
  original amount. `rate_used` alone on a home-currency expense → 400 `incomplete_original`.
  `amount_cents` with original keys must agree with them (`rate_mismatch`).
- `params` without `preset` → 400 `invalid_request` (an expense stores no params; alone they
  would be dropped).
- The merge lives in `services/expenses.py:patch_expense`; the view only translates presets.

Every PATCH (and the PUT and POST updates listed in `tests/test_partial_update_census.py`)
writes only the keys given, plus the fields derived from them, and answers with the stored object
exactly as the matching GET returns it (039).

New codes: `not_a_sub_group`, `not_a_member` (any profile outside the group, 067), `invalid_params` (bad preset params).

## Bank imports (tickets 020, 041; one of my formats since 060)

`POST groups/{id}/bank-imports/` — multipart: `file` (CSV or XLSX, ≤ 2 MiB), **`format`** (the id
of one of *my* bank formats, required since 060), optional `from_date` (`YYYY-MM-DD`). Profile
only (a guest session gets 401: guests have no formats). There are no built-in banks
([ADR 019](adr/019-bank-formats-per-profile.md)). The file must have exactly the format's
columns (any order, lines above the header allowed); rows get `source: "bank"` and ids per
[ADR 010](adr/010-mapped-bank-row-ids.md). New rows wait in the review list (021); nothing
becomes an expense until a decision there. → 201
`{batch: {id, source, label, rows_seen, rows_created, rows_skipped, started_at, finished_at},
format: {id, name}, created, duplicate, ignored, skipped: {reason: lines}, before_start,
rows: [{id, date, amount_cents, currency, description, merchant, external_id, direction,
status}]}`. `duplicate` = rows this group already holds (same id): nothing new, said so.
`skipped` reasons: `money_in` (money in while the format does not import it), `zero`,
`status:<VALUE>` (not a kept status), `direction:<VALUE>` (a `skip` direction). `ignored` = lines
without a date and an amount (balance and total lines). Without a currency column rows take the
group's currency.

`GET groups/{id}/bank-imports/{batch}/` → `{batch, rows}`. A batch with rows is readable by its
uploader only (404 for other members); a batch without rows shows its counts to any member.
Splitwise batches are not bank imports (404).

Codes: 400 `format_required` (no `format`), 404 (a format that is not mine, or deleted),
400 **`bank_format_mismatch`** (the file's columns differ, or its XLSX sheet is gone) with
`data: {format: {id, name}, missing: [col], added: [col], sheet_missing}` — the page offers
"Edit format with this file"; any refusal while parsing (`bad_bank_row` incl. the cell codes
`direction_unknown`, `amount_sign_unexpected`, `reference_not_unique`, `amount_mixed_signs`)
carries `data: {format: {id, name}}`; 400 `file_too_large`, 400 `invalid_request` (no `file`),
415 for a non-multipart body. **041:** rows dated before `from_date` are counted in
`before_start`, not staged; a byte-identical file already uploaded to this group (by anyone) →
**409** `file_already_uploaded` ("This file was already uploaded on 3 Nov"), allowed again only
with an earlier `from_date`.

**061 — one payment paid from several balances** ([ADR 020](adr/020-split-payments.md)). With a
Bank row id column, lines sharing an id on the same date and direction with different
(currency, amount) are the parts 1…N of one payment, staged one row each under
`bkpart:<fid>:<CUR>:<cents>:<ref>` (ADR 010 addendum); a line whose every mapped cell repeats an
earlier one with that id is skipped as `skipped.identical_line`; anything else stays
`reference_not_unique` with the cause in the message (`(different dates)`, `(money in and money
out)`, `(same amount and currency, other columns differ)`). The response gains `joined_earlier`:
lines that were another part of a payment this group already held under a single id — staged as
their own row instead of being counted `duplicate`. A file with id-read rows takes a
`FOR NO KEY UPDATE` lock on the group row before reading what is held (ADR 008 addendum).
Mapping keys (absent = default): `shop_amount_column`, `shop_currency_column` (what the shop got,
Wise "Target amount"/"Target currency"), `merge_parts` (`false` = parts are reviewed one by one;
absent = merged). The editor preview's rows gain `same_as`, `payment_part`, `payment_parts`, kind
`identical`; `counts` gains `identical` and `payment_groups`; sniff guesses gain the shop columns.

## Bank formats (042; mine, at app level since 060)

Profile only (anonymous and guest sessions 401). A format is its owner's alone: anyone else's id
is 404. Every multipart route reads `file` (CSV or XLSX) with the 2 MiB limit. Only create,
`PATCH`, `remap` and `DELETE` write; **no route stages rows**.

- `POST bank-formats/sniff` — multipart `file`, optional `sheet` (XLSX), `encoding`
  (`utf-8`|`cp1252`|`latin-1`), `delimiter` (`,` `;` tab `|`), `header_row`, `format` (one of mine:
  adds `diff`) → `{file_type, sheets, sheet, encoding, delimiter, header_row | null, columns:
  [{name, key, values}], guesses: {date_column, date_format, amount_mode, amount_column,
  debit_column, credit_column, money_out, decimal, thousands, description_columns,
  merchant_column, reference_column, currency_column, direction_column, direction_out,
  direction_in, status_column, status_keep, hint_columns}, lines: [{line, cells}], diff:
  {missing, added} | null}`. `key` is the normalised column name (compare by it); `values` are
  the column's most frequent cells (≤ 30), for the direction/status chips. An XLSX opens on its
  first sheet unless `sheet` is sent.
- `POST bank-formats/preview` — multipart `file`, `mapping` (JSON string), optional `header_row`
  → `{header_row, columns, clean, counts: {out, in, skipped, ignored, errors}, skipped:
  {reason: lines}, totals: [{currency, cents}] (money out; currency "" = the group's), file_errors,
  rows: [{line, kind: out|in|skipped|error, skip_reason, date, amount_cents, currency (null = the
  group's), description, merchant, hints: [{column, value}], errors: [{column, value, code}]}]}`.
  `rows` = the first 10 data lines plus every error line (≤ 50); `clean` is over the whole file.
- `GET bank-formats/` → `[{id, name, file_type, columns, column_keys, column_count, mapping,
  imports_count, created_at, updated_at, last_used_at}]` (mine, live, by name).
- `POST bank-formats/` — multipart `file`, `name` (1–60), `mapping`, optional `header_row` → 201
  the format. Re-runs the preview: not clean → 400 `mapping_preview_errors`. Two formats may
  share a header set.
- `PATCH bank-formats/{f}/` — `{name?, mapping?}`: rename, or new settings against the stored
  columns (no file, so no preview; `mapping_column_missing` for a column the format lacks; the
  file type changes only with a new sample).
- `POST bank-formats/{f}/remap` — multipart new sample `file`, `mapping`, optional `name`,
  `header_row` → the format with new `columns` and `mapping`, **same id**; clean preview required.
- `DELETE bank-formats/{f}/` → 204, soft delete (the id stays reserved); staged rows stay.

Mapping (column names in any case/spacing; stored normalised, returned in the file's spelling):
`{file_type: "csv"|"xlsx", sheet (xlsx), encoding (csv; null = automatic), delimiter (csv),
date_column, date_format: "DD.MM.YYYY"|"DD/MM/YYYY"|"DD-MM-YYYY"|"YYYY-MM-DD"|"DD.MM.YY"|
"YYYY-MM-DD HH:MM:SS" (the written day is kept), amount: {mode: "signed", column, money_out:
"negative"|"positive"} | {mode: "direction", column, direction_column, out: [..], in: [..],
skip: [..]} | {mode: "debit_credit", debit, credit}, decimal, thousands, description_columns:
[1–3], merchant_column, reference_column (the bank row id), currency_column (null → the group's
currency), fee_column (null → no fee; a fee is added by magnitude to what left the account, so a
fee-only line is a payment of the fee), hint_columns: [0–10], status: null | {column, keep: [..]}, money_in: bool}`. A column
serves one role only (Ignore = not named). Direction and status values compare trimmed and
case-folded; a value may sit in one list only. XLSX cells are read as text (a number as its
shortest exact text, a date-time as `YYYY-MM-DD HH:MM:SS`). Codes: `mapping_invalid`,
`mapping_column_missing`, `duplicate_column`, `header_row_invalid`, `invalid_name`,
`file_unreadable` (not a readable XLSX), `sheet_missing`, `file_type_mismatch`.

## Bank review list and shop rules (ticket 021)

Rows are the uploader's (as above): another member's row is 404. Shop rules are group data: every
member reads and edits them.

`GET groups/{id}/bank-rows/` → `{rows, category_splits}`. `rows`: my `pending` rows of every
batch, ordered by date, each with `suggestion: {category, category_name, decision, preset,
params, basis, rule}`. `decision` (`shared`/`personal`) is the highlighted button; `preset` and
`params` are the split the **Shared** button uses (never `personal`). Suggestion order: the
longest shop rule whose text is in the merchant or description (case-insensitive) → `basis
rule`; else the group's latest decided row for the same shop (preset and params from that row,
category from its expense) → `history`; else Uncategorized › General with its default →
`default`. (030 replaced history with merchant memory and renamed `default` to `none`; see below.) A rule or history split the members no longer fit falls back to the category split.
`category_splits`: `{<leaf category id>: {preset, params}}` — the Shared split for a category
(its default; `equal` when that is `personal` or no longer valid). When the user changes a row's
category the page shows and sends `category_splits[new]`; choosing the suggested category again
restores the suggestion's own split. The server applies the same rule when `preset` is omitted.

`POST groups/{id}/bank-rows/{row}/resolve` `{decision: shared|personal|skip, category?, preset?,
params?, remember?}` → 200 `{row, expense, rule}`. Shared/Personal create the expense with
`create_expense_from_preset` (payer = the uploader, `source` = the bank, `external_id` = the
row's, foreign rows converted at the row's date); Skip creates nothing. `remember` creates or
updates the shop rule for the row's merchant (else description). Presets accept the sheet's
`half` and `percent_payer`. 400 codes: `shared_needs_split` (Shared with
`personal`), `money_in_row`, `no_shop_text` (always skip on a row without a shop name, 064), `no_rate`, `duplicate_external_id`
(the same bank row is already an expense in another group), `invalid_params`; 409
`row_already_resolved` (since 040).

`POST groups/{id}/bank-rows/{row}/undo` → 200 row, back to `pending`; its expense is soft-deleted
(balances revert). Deciding again revives that same expense (a deleted expense keeps its
`(source, external_id)`). 400 `row_not_resolved` on a pending row. A remembered rule stays.

### Saved choices, always skip, own names, new values (ticket 064, ADR 022)

`POST groups/{id}/bank-rows/drafts` `{items: [{row, include?, category?, description?, decision?,
remember?, seen_flag?}]}` (1–500 rows, each once) → 200 `{saved: [row], refused: [{row, code,
detail}]}`. Only the sent fields change; `null` = back to the suggestion. Per-row refusals:
`not_pending`, `not_found`, `money_in_row`, `solo_group_no_split`; a category that is a main type or
another household's refuses the whole request. Send the row's `flag_key` as `seen_flag` with
`include`. A draft is its uploader's alone and is deleted by whatever decides its row.

`GET bank-rows/` rows gain:
- `draft: null | {include, category, description, decision, remember}` (null field = as suggested);
- `flag_key` — names the "possibly added" flag; `include: true` saved for another flag reads as null;
- `new_values: [{column, value}]` — skip-column values the format's sample never had;
- `skip_reason: "" | "always_skip"` — why the import itself skipped the row;
- `shop_text`, `shop_key` ("" = nothing to remember), and `saved_rule: null | {id, match_text, action,
  category, category_name, preset, params, exact, same_shop, outranks}` — what is saved for the shop now.

`suggestion.decision` may be `skip`, with `suggestion.skip_reason` `always_skip | own_account`. Such a row,
and a row whose draft changes anything but `include`, is never `bulk_eligible` (`suggested_skip`,
`row_edited`).

Skip with `remember: true` saves an always-skip rule. `shop-rules/` rows gain `action: add | skip`; a skip
rule has `category: null`, is removed with DELETE and refuses PATCH (`skip_rule_not_editable`). Saving a
rule ends the live rules of the other action for the same shop. The upload result and `last_upload` gain
`always_skipped`; `created` does not count those rows.

`GET/POST account/own-names/` (`{text}` → 201 `{id, text}`; `name_empty`, `invalid_name`) and
`DELETE account/own-names/{id}/`: my own names and account numbers, profile only.

Bank format mapping: `skip_rules: [{column, values, known}]`, at most 10, one per column, absent when unused.
`known` is set by the server from the sample; a sent one is ignored. Codes: `skip_column_too_many_values`
(over 30 different values), `skip_column_needs_sample` (a new column without a file). Skipped lines are
counted as `column:<Column>: <VALUE>`. `sniff` columns gain `distinct`.

### A payment paid from several balances (ticket 061)

`GET bank-rows/` rows gain `payment: null | {key, merged, part, of, parts: [{id, part,
amount_cents, currency, shop_amount_cents, shop_currency}], amount_cents, original_amount_cents,
original_currency}` and the list gains `last_upload: null | {batch, label, uploaded_at, skipped,
joined_earlier}` (my newest upload into this group). A complete merged payment is ONE row (its
part 1, `merged: true`, every part in `parts`); parts 2…N are left out of lists, counts and bulk
totals. `amount_cents` is the one expense's amount in the group currency (every part converted at
its own rate, fees included; null when a rate is missing — deciding then refuses `no_rate`);
the original is the shop total when every part has a shop amount in one currency, else the
largest part's currency, never the group currency, and only when a rate on the 8-decimal grid
reproduces the amount exactly. Deciding the lead (resolve, resolve-suggested, resolve-chosen,
link, undo on any part) acts on every part with one expense whose `external_id` is the payment
key. A part shown alone (`merged: false`) is an ordinary row; its expense description ends
" (part n/N)" (never learned by the shop memory).

`POST bank-rows/{id}/split` / `…/merge` → 200 `[row]`: every part of the payment `merged` false /
true. Codes: 400 `invalid_request` (not a part), 409 `row_already_resolved` (a part is decided),
409 `payment_incomplete` (merge: a part is missing). Deciding a non-lead part of a merged payment
→ 409 `payment_merged`; a merged decision whose key another expense already holds → 409
`payment_key_held`.

### Possibly added by hand, chips, Link, bulk accept (ticket 040)

`GET groups/{id}/bank-rows/?state=to_review|suggested|possibly_added|done|skipped` (default
`to_review` = my pending rows, as before; anything else → 400 `invalid_parameter`). The response
also carries `counts: {to_review, suggested, possibly_added, done, skipped}` (all five whatever
`state`) and `bulk: {count, totals: [{currency, cents}]}` = exactly the `suggested` rows. `done` =
`shared|personal|linked`, newest decision first. Each row gains:
- `possibly_recorded: {expense, description, date, amount_cents, currency} | null` — a live
  `manual` expense of the group typed with this amount and currency, paid in full by the
  uploader, within 3 days, not linked to another row (ADR 009). Computed on every read.
- `possibly_reimported: {row, description, date, status, uploaded_on} | null` (041) — a row of
  an earlier upload by the same person with the same date, amount and currency; only for
  content-derived ids (Revolut, mapped formats), never Wise (ADR 010). Computed on every read;
  these rows are counted in the `possibly_added` chip too.
- `bulk_eligible` — `suggestion.basis` is `rule` or `history`, and `possibly_recorded` and
  `possibly_reimported` are null.
- `result: {expense, description, category_name, deleted} | null` on decided rows (`deleted` =
  the expense was deleted since). Decided rows have `suggestion: null`.

`POST groups/{id}/bank-rows/{row}/link {expense}` → 200 `{row, expense, rule: null}`: status
`linked`, `expense` = the hand-typed one; **nothing is created or changed**, balances do not
move. A known shop's memory takes the expense's description and category and keeps its split; an
unknown shop gets no memory (a Link chooses no split). Errors: 404 `not_found` (row, or an
expense of another group / deleted), 400 `link_mismatch` (not a candidate for this row), 409
`row_already_resolved`, 409 `expense_already_linked`. Undo of a linked row returns it to
`pending` and leaves the hand-typed expense untouched.

**060 — money in.** Rows carry `direction` (`out` | `in`) and `hints: [{column, value}]` (the
format's Hint columns, read-only). An `in` row (only from a format with "Import money in") can be
skipped or linked, never added: resolve with `shared`/`personal`, bulk accept and
resolve-chosen refuse it with 400 `money_in_row`. Its Link target is any live expense of the group
the uploader paid part of, at least the refund's size in the row's currency (the original amount
for a foreign expense), dated on or up to 90 days before it; anything else is 400
`link_target_invalid`. Several refunds may link to one purchase, also one an `out` row already
linked; no shop memory is written. `GET groups/{id}/bank-rows/{row}/link-targets` → those
expenses `[{id, description, date, amount_cents, currency}]` (newest first, ≤ 100; `[]` for an
`out` row). The suggestion `basis` gains `hint`: no rule and no history, but a hint equals a
default category's name (never bulk-eligible). `possibly_reimported` since 060 also matches an
earlier row of the group from **any** uploader for `bk:`/`bkin:`/`bkref:` rows (same date,
amount, currency and direction; equal references when both have one), so a partner's upload of
the same statement is flagged.

`POST groups/{id}/bank-rows/resolve-suggested {row_ids: [id, …]}` (1–500) **or** `{all: true}`
(all my pending rows) → 200 `{created: [{row, expense}], refused: [{row, code, detail}], totals}`
(`totals` over the created rows). Each row is decided with its suggestion and commits on its own;
a row is refused, inside its lock, with `not_pending` (already decided — the same fact the single
route reports as 409 `row_already_resolved`), `possibly_recorded`, `no_confident_suggestion`,
`possibly_reimported` (041), `not_found` (not my row), or any validation code (`no_rate`, `duplicate_external_id`, …).
400 when both or neither of `row_ids`/`all` are sent.

A second decision on one row (two tabs, two people) is **409** `row_already_resolved` (was 400
before 040), and never a second expense.

`POST groups/{id}/bank-rows/resolve-chosen` (053, the desktop review's Import) `{items: [{row,
decision: shared|personal|skip, category?, preset?, params?, description?, remember?,
add_anyway?}]}` (1–500, a row at most once, else 400) → 200 `{created: [{row, expense}], refused:
[{row, code, detail}], skipped: [row], totals}`. The person's own choice per row, same commit rule
as `resolve-suggested` (each row on its own). A row flagged `possibly_recorded` /
`possibly_reimported` is refused per row, **inside its lock**, unless its item carries
`add_anyway: true` (the page sends it only for rows that were flagged when the person included
them), so a row flagged after the page read is never added silently. A `shared` item in a solo
group is refused per row (`solo_group_no_split`). The single `bank-rows/{id}/resolve` (the
phone's "Add anyway") never checks the flags.

`GET groups/{id}/shop-rules/` → live rules `{id, match_text, category, category_name, preset,
params, created_by, last_used_at}`; `POST` → 201; `PATCH groups/{id}/shop-rules/{rule}/`;
`DELETE` → 204 (soft). 400 `duplicate_rule` (same text, case-insensitive), `invalid_category`
(a main type), `invalid_params`/`empty_members` (a split the group cannot take).

## Merchant memory (ticket 030)

Every Shared/Personal decision on a bank row is remembered per group under the shop's
`merchant_key` (lower case, payment-processor prefix, every token with a digit, trailing legal
forms/cities/country codes removed: "ESSELUNGA SPA 4417 MILANO" and "Esselunga S.p.A. 0921" →
`esselunga`). The most recent choice wins; Skip learns nothing; Undo resets the memory to the
newest remaining decision linked to it, or forgets it. A manual expense whose description has a
known key refreshes that memory's description and category (not its split).

Bank review changes: `suggestion` gains `description` (the remembered one, else the bank text)
and `times_used` (0 when nothing is remembered); `basis` is `rule` | `history` | `none` (was
`default`). Order: shop rule (also matched against the row's `merchant_key`) → memory →
Uncategorized › General. `resolve` accepts `description` (≤ 300; blank → 400
`invalid_request`); omitted → the suggestion's.

`GET groups/{id}/merchants/[?text=…]` → live memories `{id, merchant_key, description, category,
category_name, preset, params, times_used, last_used_at}` by most used; with `text`, the one for
that text's key (0 or 1 rows; since 069 the add form reads `descriptions/` instead).
`DELETE groups/{id}/merchants/{m}/` → 204 (Forget, soft). `POST groups/{id}/merchants/{m}/make-rule`
→ 201 shop rule with `match_text` = the key; errors as shop rules (`invalid_params` when the
stored split no longer fits the members). Any member of the group.

## Analytics (ticket 022)

Data only, for the dashboard step; built in `ledger/services/analytics_report.py` from
`services/analytics.py` and `services/home.py`, so every figure equals the service's to the cent.
Spending is the owed share (FACTS), in cents.

| Path | Params | Access |
|---|---|---|
| `groups/{id}/analytics/` | `from`, `to`, `by=member\|category\|month\|member_category`, `level=1\|2` | any member, guests included (the group's own spending, guests' shares counted); outsider 404 |
| `home/analytics/` | `from`, `to`, `by=member\|category\|month`, `trips=lines\|spread`, `level=1\|2` | the caller's main group plus active linked sub-groups, profiles only: guest session or anonymous → 401 `not_authenticated`, a profile without a main group → 404 |
| `groups/{id}/analytics/people/`, `home/analytics/people/` (063) | `from`, `to`, `kind`, `category`, `a`, `b` | as the two rows above: Compare people |
| `home/analytics/trip/{group_id}/` | `from`, `to`, `level=1\|2` | same 401/404; a group not linked into the caller's Home (or missing) → 404 |

Response: `{currency, from, to, rows: [{key, label, cents}]}`; `member_category` and the trip
breakdown nest: `rows: [{key, label, cents, rows: [{key, label, cents}]}]`, the outer `cents`
being the sum of its inner rows. Every key is a string:

| Row | key | label | order |
|---|---|---|---|
| member | member id | display name | member id; `by=member` lists every member, 0 included |
| category | category id | level 1 the name, level 2 `Parent › Child` | cents desc, then key |
| trip line (Home `by=category&trips=lines`) | `trip:<group_id>` | trip name | with the categories |
| month | `YYYY-MM` | same | ascending, months with spending only |

Defaults: `from`/`to` are the current calendar month (server date), `by=category`, `level=1`,
`trips=lines`. `trips` changes only `by=category` (member and month totals are the same in both
modes; the totals are equal in both modes, the rows differ). Home trip guests and Home guests
never appear in Home analytics. The trip breakdown is in Home's currency, keyed by the trip's own
member ids. 400 codes: `invalid_date` (`from`/`to` not an ISO date), `invalid_range` (`from` after
`to`), `range_too_long` (`to` on or after `from` + 5 years), `invalid_by`, `invalid_level`,
`invalid_trips`, `no_rate` (a Home figure needs a missing rate).

Home `by=member_category` is not offered yet (400 `invalid_by`): `home.py` has no such function.
The dashboard ticket may need it; it would be added from the same converted cells.

### Insights additions (ticket 027)

Built in `ledger/services/insights.py` from the same `analytics`/`home` reads; all additive.

| Param / by | Where | What |
|---|---|---|
| `total_cents` (response) | every report except `top_expenses` | sum of the rows' `cents` |
| `per_month_cents` | whole year | total / months elapsed (12 for a past year, today's month number for the current one), half-even; else `null` |
| `compare=prev\|last_year` | `by=category` over a whole calendar month or year | `prev`: previous month / year; `last_year`: same month a year earlier (a year: the previous year). Adds `compare: {from, to, total_cents}`, per row `compare_cents` + `diff_cents` (a key in one period only counts 0 in the other; rows with `cents: 0` sort last), and `changes`: the top 3 rows by `\|diff_cents\|` (then key; unchanged rows never listed). In `trips=lines` a trip line takes part like a category. Any other `by` or a free range → 400 `invalid_compare` |
| `category=<level-1 id>` | `by=category\|month\|member\|member_category\|fixed_flexible\|top_expenses` | that category and its children only; with `level=2` the labels are the child names only. In Home `trips=lines` mode trips are left out (there a trip is its own line, so the figures match the category's bar); `trips=spread` includes the trips' expenses of that category. A child or unknown id → 400 `invalid_category` |
| `by=fixed_flexible` | group, Home | rows `fixed` (expenses with a `recurring_rule`) and `flexible` = total − fixed. **How `fixed` is converted in Home:** the trip cells are read again with only rule-created expenses and each such cell is converted at its date, half-even. A foreign-trip cell that mixes a rule-created and a manual expense on the same (date, member, category) is therefore rounded twice: the whole cell for the total, the rule part alone for `fixed`. `flexible` is the difference, so `fixed + flexible = total` always, but `flexible` can differ by a cent per mixed cell from converting the manual part on its own |
| `by=year` | group, Home | rows `YYYY` (years with spending), from 1 Jan of the first live expense's year (Home: main group and linked trips) to 31 Dec of today's year; `from`/`to` are ignored and the response echoes the computed range. Exempt from the 5-year limit (the Splitwise history spans six calendar years) |
| `by=day` (ticket 051) | group only (Home and trip drill-down → 400 `invalid_by`) | the group's WHOLE span, like `by=year` `from`/`to` are ignored: `from`/`to` = first and last live expense date (`null` without expenses), `days` = that span counted inclusively. When `days ≤ 60` (`insights.DAY_CARD_MAX_DAYS`) one row per day, zero days included: `key`/`label` `YYYY-MM-DD`, `cents` the owed shares of every member (guests too); `per_day_cents` = total / days half-even; `tallest` = up to 3 keys by cents desc (ties → earlier date; zero days never). `total_cents` is always the span's real total (owed shares first..last). Longer span: `rows: []`, `total_cents` still the real total (never 0 for a span that spent), `per_day_cents: null`, `tallest: []` (the card is not shown). `compare` → 400 `invalid_compare`, `category` → 400 `invalid_category` |
| `by=trip` | Home only (group → 400 `invalid_by`) | per linked trip with Home spending in the range, ordered by first date: `key` `trip:<id>`, `cents`, `first`/`last` (first and last date with a Home share), `days` (inclusive), `per_day_cents` (half-even) |
| `by=top_expenses` | group, Home, trip drill-down | the 3 biggest single expenses by our owed share: `key` `expense:<id>`, `label` description, `cents`, `date`, `category` (the expense's own category name). Home: trip expenses only with `trips=spread`. Each trip expense is converted once at its date, so these are not cells and need not sum to a category figure; no `total_cents` |
| trip drill-down `by=member_category\|category\|top_expenses` | `home/analytics/trip/{id}/` | default `member_category` (the 022 nested shape); `category` sums the members per category |

### People: Spent, Paid, Shared, Personal (ticket 063)

**Words.** **Spent** = a person's own share of expenses (their splits). **Paid** = the money that
left their pocket (their payer rows). Spent is **Shared** (expenses in which more than one member
has a share > 0) plus **Personal** (exactly one member has). Personal is read from the shares, not
from `split_type`: `full_for_other` is Personal for the one who owes it, also when someone else
paid. Guests' shares count when deciding it. Settlements are neither and never counted.

**Home belongs to the caller (ADR 021).** Every Home read — `home/analytics/…`, `home/expenses/`,
budget status, the weekly push and the budget alerts — counts a linked group only when the CALLER is
a member of it and has it actively linked. Within such a group a household profile counts while
their own link is active. A group only the partner is in changes no figure and is never named; its
id answers like one that does not exist. So two partners can see different Home totals, and a
different "spent" on the same budget.

| Param | On | What |
|---|---|---|
| `person` | every analytics route | one person's figures: a **member id** in `groups/…`, a **profile id** in `home/…`. Not counted there → 400 `invalid_member`, the same whether or not the id exists |
| `measure=spent\|paid` | every analytics route | default `spent` |
| `kind=all\|personal\|shared` | every analytics route and both expense lists | default `all` |

They apply to every `by`. `by=day` keeps the group's span; `by=trip` keeps the trip's own dates (only
`cents` follow the person); `by=top_merchants` still needs a household share for a visit;
`by=subscriptions` with `paid` gives a rule's whole yearly amount to its payer. `budgets/status/` takes none: its rows name their person (071).

In a group the Spent of everyone equals the Paid of everyone. In Home they can differ: a guest may
have paid for the household, or the household for a guest.

**Compare people** (`…/analytics/people/`): `{currency, from, to, total_cents, people: [{person,
label, color_slot, spent_cents, shared_cents, personal_cents, paid_cents}], over_time: {unit, rows:
[{key, people: [{person, cents}]}]}, categories: [{key, label, cents, people, diff_cents}], pair: {a,
b} | null, differences: [{key, label, a_cents, b_cents, diff_cents}]}`. Everyone is listed in member
order, 0 included; Home lists the main group's profiles under their names there. `kind` narrows every
amount except `shared_cents`/`personal_cents`. `unit` is `day` (the group's whole span, as `by=day`)
for a group of at most 60 days, else `month`; Home is always `month`. `category` (level 1) lists its
level-2 children. The pair is `a`/`b` or else the caller and the first other person; unknown or equal
→ 400 `invalid_member`. `diff_cents` is always `a − b`: positive reads "a … more than b".
`differences` are the 5 largest `|diff_cents|` (then key), equal categories left out. Trips are always
spread into their categories. `color_slot` (1–8, also on `members[]` of the group detail) is computed
for the caller: their household first, then the others in member order.

### Year in review (ticket 065)

`GET groups/{id}/analytics/year/` and `GET home/analytics/year/`, both with `year` and `person` (ids as
in 063). Access as the other analytics routes. Always Spent; Home spreads trips into their categories.

- `year`: 1900 … this year, else 400 `invalid_year`; default the newest of `years` (everyone's years with
  spending). A year without data is 200 with zeros. A group whose expenses span at most 60 days → 400
  `year_review_too_short`; Home is never refused.
- `running` and `until`: in this year, the last day counted (today, or a later expense date).
- `compare` `{from, to, total_cents, diff_cents}` **or** `no_compare` `{reason, first}`, never both.
  `first_year`: no earlier year. `starts_later`: the first spending (of the person, and in Home of the
  main group alone) falls after 31 January of the year before. `empty`: nothing spent that year. Without
  a comparison the answer holds no figure of the year before: `grew` and `shrank` are `[]`.
- A running year is compared with the **same days** of last year, a past one with the whole year. So
  while the year runs, `compare` differs from `by=category&compare=prev`.
- `months` (always 12), `highest`, `lowest` (finished months since the first expense only; both null with
  fewer than two), `categories`, `grew`/`shrank` (three each, with `compare_cents`/`diff_cents`),
  `people` (as Compare people; `[]` for one person alone), `trips` (Home only, groups of `kind` trip),
  `trips_total_cents` (their sum), `top_trip` (a key), `shops_by_money`, `shops_by_visits` (five each; in
  Home the main group's), `fixed_cents`/`flexible_cents`, `subscriptions` `{per_year_cents, count}` (running
  year only, else null), `top_expenses` (five).

Every figure is read from the service behind the matching `by=`. `home.one_read_per_trip()` reads each
trip once per report; it lives for one request and stores nothing.

### Subscriptions and top shops (ticket 031)

| by | Where | What |
|---|---|---|
| `by=subscriptions` | group, Home | one row per tracked payment (066: `key` `tracked:<id>`, `tracked_id` instead of `rule_id`, `frequency` may be `weekly`; a stopped one or one a rule stands for is left out) and one per active recurring rule (live, not paused, `end_date` empty or ≥ today in Rome; a future `start_date` counts): `key` `rule:<id>`, `label` the rule's description, `cents` our yearly share, `rule_id`, `group_id`, `group_name`, `frequency` (`monthly`\|`yearly`); rows with a 0 share are left out; ordered by cents desc, then rule id. `total_cents` per year, `per_month_cents` = total / 12 half-even, `projection_cents` `null`. `from`/`to` are echoed but change nothing. `compare` → 400 `invalid_compare`, `category` → 400 `invalid_category`; `trips` is ignored |
| `by=top_merchants` | group, Home | the 5 biggest shops of the period: `key` `merchant:<merchant_key>`, `label` the shop's remembered description (030 memory) or else the newest expense's description, `cents` our share summed, `count` visits, `merchant` the key. No `total_cents`. Range limit as usual; `compare`/`category` refused as above |

**What "yearly share" means.** The rule's yearly amount (`amount × 12` monthly, `× 1` yearly) is
split ONCE with the rule's split (the one floor-and-leftover rule), and the counted members'
parts are summed: Netflix 17.99 monthly 50/50 is 107.94 a year. It is a commitment per year, not
the sum of generated expenses: twelve generated 9.00/8.99 occurrences sum to 108.00 or 107.88,
so the figure can differ from them by a few cents. Home counts the main group's members with a
profile plus, in a linked sub-group, the members of the profiles whose link is active (each rule
once, with both partners' shares when both linked it); guests never count. A foreign sub-group's
line is converted once at today's rate (`no_rate` as elsewhere). The group endpoint counts every
member of that group.

**Who counts as a shop visit.** Expenses with source `manual`, `revolut` or `wise` (Splitwise
history and rule-created expenses are not visits) and a share > 0 for a counted member, grouped by
`merchant_key(description)`; a blank description (key `""`) is left out. Home reads the main group
only (`profiles_only`), never trips: a trip is a trip line in Insights.

**`merchant` on the expense list** (`groups/{id}/expenses/?merchant=<key>`, combinable with
`from`/`to` and the other filters): the expenses the **Home** Top shops card counts for that key —
shop sources, a share > 0 for a member with a profile, same `merchant_key` — so its `count`
equals the Home card's visits. It does not match the group-scope `by=top_merchants` count, which
counts every member's share. Blank → 400 `invalid_request`. Since 032 the key is the stored,
indexed `Expense.merchant_key` (same meaning, same predicate, one subquery).

### Found payments (ticket 066)

`GET groups/{id}/subscriptions/`, any member: `{currency, suggestions, tracked, dismissed}`. The rules are in
`docs/adr/023-found-subscriptions.md`.

- Every suggestion and tracked row: `label` (newest payment's description), `frequency`, `amount_cents` in
  `currency` (the original one), `group_amount_cents`, `last_date`, `next_date`, `per_year_cents` (group currency:
  newest payment × 52, 12 or 1), `count`, `by_bank` (one of the last three payments came from, or is linked to,
  a bank row) and `rule_draft`: a body for `POST recurring/`, null for weekly.
- Suggestions add `expense` (the newest payment, which names the suggestion), `default_action` (`track`\|`rule`)
  and `reason` (`bank`\|`weekly`\|`foreign`\|`""`).
- Tracked rows add `id`, `stopped`, `price_change` `{old_cents, new_cents, since, per_year_cents}` or null (original
  currency, for 12 months) and `counted_by_rule` `{id, description, amount_cents}` or null. With no payment left
  the amounts and dates are null.
- `dismissed`: `{id, label}`.

`POST groups/{id}/subscriptions/` `{expense, action: "track"|"dismiss"}` → 201 `{id, label}`. Nothing here ever
creates an expense. `POST recurring/` with `from_suggestion` (that expense id) or `from_tracked` (the id) creates the
rule and the answer in one transaction. Refusals write nothing:

| Case | Answer |
|---|---|
| both sources | 400 `invalid_request` |
| the payment is weekly | 400 `weekly_rule_not_supported` |
| not the newest payment of a current suggestion here | 409 `suggestion_gone` |
| `from_tracked` unknown, in another group, or dismissed | 404 `not_found` |
| `from_tracked` already became a rule | 409 `already_a_rule` |
| DELETE on something not dismissed | 409 `not_dismissed` |

### Look ahead (ticket 080, ADR 035)

| Route | Who | Answer |
|---|---|---|
| `GET groups/{id}/analytics/look-ahead/`, `GET home/analytics/look-ahead/` | members and guests; a profile with a Home | the running month. Params `person`, `measure`, `kind` as on the other reports |
| `GET groups/{id}/recurring/upcoming/` | members and guests | `{currency, today, to, total_cents, rows}`: known payments up to today + 29 days, whole amounts of the group |

The first answers `{currency, today, from, to, spent_cents, dated_later_cents, known {total_cents, rows}, known_end_cents, estimate, expected, usual_month_cents, unanswered}`.

- `spent_cents` = the month's `total_cents` of the other reports; `dated_later_cents` is its part dated after today.
- A known row: `{key, label, date, cents, rule_id, tracked_id, group_id, group_name, state}`; one of the two ids is set. `state`: `due`; `late` (expected before today, not recorded);
  `in_review` (waits in the CALLER's own bank review, with the row's amount). Dates before the 1st are never listed. Foreign groups at today's rate, per member.
- `estimate` (null with fewer than 2 full months): `{cents, months ["YYYY-MM"], days_left, left_out [{expense_id, label, date, cents}]}`. `cents` = everyday spending of the last 3 (or 2) full months ×
  days left / days in them, half-even. Everyday leaves out recurring payments, linked trips and the one-off purchases in `left_out`.
- `expected` (null together with `estimate`): `{cents, low_cents, high_cents}`; `cents` = spent + known + estimate, always the middle.
- `usual_month_cents`: the middle total of those months (two: their average). `unanswered`: payments that look recurring and are in no part, `[{label, group_id, group_name}]`.
- 400 `invalid_member` (`person` is nobody here), `no_rate` (a planned foreign payment without a rate).

## Search and filters (ticket 032)

`GET groups/{id}/expenses/` — every parameter is optional and they AND together:

| Param | Meaning |
|---|---|
| `q` | every whitespace-separated word (≤ 10, ≤ 100 chars in all) must appear in the description, the notes or the shop key; case- and accent-insensitive ("cafe" finds "Café"); `%` and `_` are plain characters. Only spaces → 400 `invalid_request` |
| `from`, `to` | inclusive, on the expense's own date (the group's day, never UTC); `from` > `to` → 400 `invalid_range` |
| `category` | a level-1 id includes its children |
| `merchant` | a shop key (Top shops, see above) |
| `payer` | a member of this group with a payer row > 0; another group's member → 400 `invalid_member` |
| `member` | paid or owes (unchanged) |
| `min_amount`, `max_amount` | **integer cents**, inclusive, on `amount_cents` (group currency); min > max → 400 `invalid_range` |
| `source` | `manual`, `bank` (= revolut + wise), `splitwise`, `recurring`; anything else → 400 `invalid_source` |
| `has_receipt` | (070) `1` = only expenses with a photo or PDF. The page's own address says `receipt=1`; the two names differ on purpose |
| `split_type` | (057) comma-separated split types, any of them: `split_type=equal,personal`; values from `equal`, `personal`, `full_for_other`, `percentage`, `exact`, `shares`; blank parts ignored (empty = no filter); anything else → 400 `invalid_parameter` naming `split_type` |
| `sort` | (053, every column 057) `±date` (default `-date`), `±amount`, `±description`, `±category`, `±payer`, `±share`, `±split`, `±source` (`-x` = descending); ties by id in the same direction, so pages never overlap; anything else → 400 `invalid_parameter`. Text sorts fold case and accents (`public.sharelo_fold`) then the raw text ("Émile" before "Zoe"); `category` = the label "Parent › Child" (a level-1 category before its children); `payer` = the single payer's name, rows with several payers after every single payer (ascending); `share` = the viewer's member's owed cents (0 when none); `split`/`source` = the stored enum string. Home `amount` sorts by `home_amount_cents`; Home refuses `payer` and `share` (400 `invalid_parameter`: those cells are blank for linked-trip rows) |

`POST groups/{id}/expenses/bulk/` (053, the desktop bulk bar) `{ids: [id, …] (1–500), action:
set_category|delete, category?}` → 200 `{updated: n}` / `{deleted: n}`. One transaction, all or
nothing: an id that is not a live expense of this group → 404 `not_found` naming it, nothing
written. Each row goes through the single edit (category) or the soft delete.

The page adds `summary: {count, total_cents, our_share_cents, amount_min_cents, amount_max_cents}`
over the **whole** filtered set, not the page. `amount_min_cents`/`amount_max_cents` (057) are the
lowest and highest amount over the rows matching **every filter except `min_amount`/`max_amount`**
(the range's bounds; null when no row), in the list's currency — the amount the Amount column shows,
never `original_amount_cents` (Home: the converted Home amount). Amounts are always > 0 (DB
constraint `expense_amount_positive`). `total_cents` sums `amount_cents` (personal rows included, as `month_totals`).
`our_share_cents` is the household's owed share: the members whose profile is in the viewer's main
group (the household), plus the viewer's own member; a guest session counts only itself. In the main
group this is Insights' `profiles_only` figure, so a category/date filter gives the Insights
category figure (trips as lines).

`GET home/expenses/` — the same parameters over the main group plus every active-linked trip
(guest 401, no main group 404). `payer` is a **profile id** here (member ids differ per group); a
profile outside the household → 400 `invalid_member`. Rows add `group_id`, `group_name` and
`home_amount_cents` (the row converted to Home's currency at its own date, half-even); the page
adds `currency`. `min_amount`/`max_amount` compare the converted amount. `summary.total_cents` is
the sum of the converted rows; `our_share_cents` is the main group's profiles' share plus each
trip's linked profiles' share converted per (date, member, category, personal or shared) cell exactly as Insights, so
it equals `home/analytics/?by=category&trips=spread` `total_cents` for the same range to the cent
(and can differ by a cent from the row conversions). `month_totals` are in Home's currency.

**The list behind a number (063).** `share_of=<person>` keeps expenses in which that person has a
share > 0; `kind` as above; ids are member ids on the group list and profile ids on the Home list
(others → 400 `invalid_member`). The Home list also takes `group=<id>` (one counted group; else 400
`invalid_group`) and `our_paid=1` (paid by the household). `summary` then carries `share_of_cents`,
`payer_cents` (with `payer`) and `our_paid_cents`, `null` otherwise: over the same converted cells as
Insights, so each equals the number that opened the list to the cent. On the Home list `payer` and
`share_of` follow the links: a trip that person has not linked is not listed for them.

Matching: the search text is `public.sharelo_search_text(description, notes, merchant_key)`
(lower + unaccent, NULL-safe), indexed with a trigram GIN index; the search words go through the
same SQL fold. The shop key is computed in Python (`merchants.merchant_key`: casefold + NFKD), so
the two folds can disagree on a few letters ("ß" is "ss" for the key but stays "ß" for the
search, "ø" likewise); each side compares like with like, so each filter is self-consistent.

## Export as CSV or Excel (ticket 072)

| Route | Who | Query |
|---|---|---|
| `GET groups/{id}/expenses/export/` | whoever can read the list, guests too | every filter of `GET groups/{id}/expenses/` and `sort`, no `page` |
| `GET home/expenses/export/` | as `home/expenses/` | every filter of `home/expenses/` and `sort` |
| `GET groups/{id}/analytics/people/export/`, `home/analytics/people/export/` | as the report | the report's; `category` adds that category's table instead of the main ones; `over_from`, `over_to` = the range of the chart (default `from`, `to`) |
| `GET groups/{id}/analytics/year/export/`, `home/analytics/year/export/` | as the report | the report's |

All take `file` = `xlsx` (default) or `csv`, and `separator` = `comma` (default) or `semicolon`. The lists also take `payments` = `0` or `1`.
`separator` and `payments` change a CSV only. The parameter is not called `format`: DRF uses that name itself. The answer is an attachment
`sharelo-<group>[-compare|-year-<year>]-<Rome date>.<xlsx|csv>`; an error is the usual JSON. Above 20,000 expenses: 400 `export_too_large`.

**Rows** are exactly those of the list with the same query, in its order, read at one moment. Columns: Date, Description, Category, Sub-category, Amount,
Currency, Original amount, Original currency, Rate (these three only for a foreign expense), Paid by, Split, one column per member with their share, Notes, Source.
The Home list adds Group and "Amount in <Home currency>" (`home_amount_cents`); shares stay in the row's own currency and add up to Amount. In
Home a person has one column in all groups: the household under its main-group names, others as "Zoe (Oslo)", from their newest membership in the
listed groups. Categories have their name whoever owns them.

**XLSX:** sheets Expenses, Totals and Payments (none in a solo group), real dates and numbers. A text that looks like a formula stays
exactly as typed: its cell is a text with Excel's `quotePrefix`. **CSV:** UTF-8 with a BOM. A text like `=1+1` gets a leading `'`, which the reader sees:
a CSV has no other way to say "text". `semicolon` also writes decimal commas.

**Payments** are those of the listed groups between `from` and `to`; the other filters do not apply. With `payments=1` a CSV starts with a Type
column (`expense`, `payment`), has a "Paid: <name>" column per person before the shares, and lists the payments after the last expense: the amount is
in the payer's Paid column and in the receiver's share column. So over an unfiltered group file, the sum of "Paid: Ann" minus the sum of "Ann" is Ann's balance. In a Home
file each row adds up the same way, but the columns hold several currencies, so sum them per Currency; a payment has no amount in the Home currency.

**Reports:** the tables of the page with their amounts, one sheet each, in a CSV below each other under their titles. No percentages. Year in review has every
category, not only the six on the page, and no figure of the year before when the page does not compare.

## Budgets (tickets 029 and 071)

Limits per category on a **main group** (Home), monthly or yearly, of the whole group or of one person. Every route requires a
profile whose `main_group_id` is `{id}`: a guest session gets 401 `not_authenticated`, any other group (a trip, another household) 404
`not_found`, as Home analytics do.

| Route | Body / params | Answer |
|---|---|---|
| `GET groups/{id}/budgets/` | | the live budgets the caller may see: `[{id, category, category_label, level, amount_cents, period, person_id, person_name, mine, visible_to_others, carry_over}]`; `amount_cents` = this month's or year's limit; `person_id` (a profile id) null = the whole group's |
| `POST groups/{id}/budgets/` | `{category, amount_cents}`, optional `period` (`monthly` \| `yearly`), `person` (`group` \| `me`, never an id), `carry_over`, `visible_to_others` | 201 with the row; 400 `invalid_category`, `invalid_amount` (≤ 0), `carry_over_monthly_only`, `not_personal` (visibility on a whole-group budget); 409 `budget_exists` (same category, period and person) |
| `PATCH groups/{id}/budgets/{bid}/` | any of `amount_cents`, `carry_over`, `visible_to_others` | 200 with the row; the same refusals; `{}` → 400 `invalid_request` |
| `DELETE groups/{id}/budgets/{bid}/` | | 204 (soft delete) |
| `GET groups/{id}/budgets/status/` | `month=YYYY-MM` (default: this Rome month): its monthly budgets and the yearly ones of its year; or `year=YYYY`: the yearly ones only | `{currency, month, year, rows}` (`month` null with `year=`); 400 `invalid_month`, `invalid_parameter` (bad year, or both) |
| `GET groups/{id}/budgets/suggestion/` | `category` (required), `person=group\|me`, `period` | `{currency, months: [{month, cents}], average_cents, suggested_cents}` |

**Who sees what (ADR 029).** Whole-group budgets: everyone whose Home this is, and everyone may change them. A personal budget: its owner; others
only while `visible_to_others`, and then a change answers 403 `not_your_budget`. A hidden one answers exactly like an id that does
not exist (404). A personal budget whose owner no longer has this group as Home is shown to nobody.

A status row has the fields of the list row plus `budget_id`, `category_id`, `period_from`, `period_to`, `limit_cents`, `carried_cents`, `available_cents`,
`spent_cents`, `remaining_cents` (negative when over), `over_by_cents` (≥ 0), `percent_tenths` (spent / available in tenths of a percent, floored; null when
nothing is available), `state`, `projected_cents` (080: spent + known payments + everyday estimate of its categories and owner; the running month of a monthly budget only, null when a planned
payment has no rate), `projected_over`, `projected_estimated` (false: no estimate, so the end is "at least" this),
`year_passed_tenths`, `expected_cents`, `ahead_cents` (the current year of a yearly budget only).

- **Spent** is the Insights figure with trips spread: our shares (profiles of the main group, never
  guests) plus every active-linked trip, each (date, member, category) cell converted at its date.
  A level-1 budget counts its own category and its children. A personal budget counts its owner's shares: Insights with that
  `person`. Always through the CALLER's Home. Nothing is stored.
- **State** (integers only), against `available_cents`: `over` when spent > available; `warning` when spent × 100 ≥ available × 80
  (exactly 80.00 % and exactly 100.00 % are both `warning`); otherwise `ok`.
- **Carry over** (monthly only): `available = limit + carried`, and `carried` = what the month before left (+) or overspent (−), its own
  carried amount included. 0 in the month it is switched on; null when it is off or the month before is not finished.
- **Pace:** `expected = limit × days passed (today included) / days in the year`, half-even; `ahead = spent − expected`.
- **History:** limit and carry over are `BudgetLimit` rows with `valid_from` = the 1st of the Rome month the
  change was made in, for a yearly budget 1 January of that year; a period uses the latest row that is not later. So changing a limit in
  December leaves November as it was. Two changes in one period keep one row. A deletion applies
  from the period it is made in: earlier ones still show the budget; the category can then
  get a new budget. `visible_to_others` has no history.
- **Suggestion:** the average of the last six full months, counted as the budget would be; up to and including the month of Home's first
  expense nothing is full. Yearly: the sum × 12 / months, divided once. Both amounts are null without full months or spending.

## Trips (ticket 081, ADR 036)

Only for groups of kind `trip`. Members and guests read; dates and budgets need an account (guest: 401).

| Route | Notes |
|---|---|
| `GET groups/{id}/trip/` | `{currency, start_date, end_date, views}`. `views` is empty while no date and no budget the caller sees is set, and for a group of another kind |
| `POST groups/` (091) | `kind` (absent: Home for the main group, else Other; 400 `invalid_kind`) and `trip: {start_date?, end_date?, budgets?: [{amount_cents, person, visible_to_others?}]}`, only with `kind: "trip"` (else 400 `not_a_trip`). The checks and codes of the routes below, all in one transaction: a refusal creates no group. Here `person: "group"` is allowed although the group has one person |
| `PATCH groups/{id}/trip/` | `{start_date?, end_date?}`, each a date or null. 400 `trip_needs_start`, `invalid_range`, `not_a_trip` |
| `POST groups/{id}/trip/budgets/` | `{amount_cents, person: "group" or "me", visible_to_others?}`. 409 `budget_exists`; 400 `invalid_amount`, `not_personal` (only a personal one is shared), `solo_group` (alone in the group: `me`), `not_a_trip` |
| `PATCH`, `DELETE groups/{id}/trip/budgets/{b}/` | `{amount_cents?, visible_to_others?}`. The whole group's: any member with an account; a personal one: its owner. Shared by somebody else 403 `not_your_budget`, hidden 404 as an unknown id |

`PATCH` and `POST` under `trip/` answer with the whole trip, as `GET`. `invalid_amount`, `not_personal` and `budget_exists` carry `data: {"person": "group" or "me"}`, the budget they are about (091).

- **Views:** everyone (`person_id` null), me, and each person who shares a budget. In a group of one only me, and everyone too while it has a budget for everyone (091). Amounts are owed shares, as "Spent" in Insights.
- **`days`:** one row per date, from the earliest date on earth now to two weeks after the latest, as if nothing more is recorded. The device takes the row of its own date.
- **In advance:** `per_day` on the expense when set; else dated before `start_date`, or category Plane or Hotel (the default ones). `advance.rows` holds the 20 largest with the reason.
- **A row:** `advance.cents + before_cents + today_cents + later_cents = total_cents`. With `left = budget − advance − before − later` and `n = days_left`:
  `can_spend_cents = ⌊left / n⌋ − today`. Below 0 it is null and `over_cents` says how much, with `state` `over_today`, or `over_budget` when `left − today` is below 0.
  `coming_days_cents` = `⌊(left − today) / (n − 1)⌋`; before the trip, what the budget leaves for each day of it.
  `average_cents` = before / finished days. `plan_diff_cents` = left − (budget − advance) × n / all days; plus is under the plan.
- **`local`:** the main figure in the currency most expenses of the last three days were paid in, at the latest stored rate. Null for the group's own currency or without a rate.

`per_day` (true, false or null = automatic) is a field of every expense, on `POST` and `PATCH expenses/`. `GET groups/{id}/` has `trip_start`.

### A finished trip (ticket 082, ADR 037)

| Route | Notes |
|---|---|
| `GET groups/{id}/trip/summary/` | members and guests; a group of another kind: 400 `not_a_trip` |
| `GET trips/compare/` | `{currency, trips}`: every group of kind `trip` this session is in, the account's and a guest's own, newest first. Without a session an empty list, as `GET groups/` |

- **`finished_from`** (both, and `GET groups/{id}/trip/`): the trip is over when the device's date is this or later. The day after `end_date`; without one, 14 days after the last expense (by its date, at least
  `start_date`), and null while no expense counts per day. The figures are always sent; the client decides whether to show them.
- **`first`, `last`, `days`:** the dates as set; a missing one from the expenses that count per day, or from all when none does. Inclusive.
- **`from`, `to`:** the range of all expenses and days. `analytics/?by=category` over it has the same `total_cents` and `categories`.
- **`people_count`:** people with a share above 0 in at least one expense. `per_person_day_cents` = total ÷ (`people_count` × `days`), half-even; null without people or days. `people` lists every member;
  `expense_count` 0 = not counted.
- **`advance_cents` + `on_spot_cents` = `total_cents`**, by the rule of the trip card.
- **`top_day`:** the day of the trip with the largest total, a tie: the earlier. **`top_expenses`:** five.
- **`budgets`:** those the caller may see (ADR 036); `left_cents` below 0 = over.
- **`converted`** (compare): total and average in `currency` (the main group's, else EUR), each day at its own rate; null without a rate.

## Shopping list (ticket 093, ADR 041)

`PATCH groups/{id}/ {pantry_on}` is the switch (an account is needed, as for `kind`); `POST groups/` takes `pantry_on` too. `pantry_on` is in the groups list and the group detail.
The switch only decides what the app shows: the routes work without it, so changes that waited on a phone are not lost. Guests may use all three.

| Route | |
|---|---|
| `GET groups/{id}/shopping/` | `{revision, items[]}`: rows that are neither removed nor finished. `amount_milli` is thousandths of `unit` (`g`, `ml`, `piece`), or null with `""`. One row per adding: lines are summed by the app |
| `GET groups/{id}/shopping/suggestions/` | at most 200 `{name, section}` that were ticked before, the most often first |
| `POST groups/{id}/shopping/changes/` | `{member, changes: [1–50]}` → `{results: [{id, result, code}], list}`. Carried out in order, each `id` once |

Changes: `add` {item, name, amount_milli?, unit?, note?}, `edit` {items, name, …}, `tick`, `untick`, `remove`, `restore`, `finish` {items}, `section` {name, section}. `item` and `items` are row ids made on the device.

- `result`: `done`; `gone` (an edit whose rows were all removed or finished; an unknown or foreign row id counts as such); `refused` with `invalid_name` (1–100 characters), `invalid_note` (200), `invalid_amount`, `invalid_section`, `list_full` (300 rows),
  `client_id_used`. A refused change does not stop the others.
- For the whole request: 400 for a wrong shape, 409 `other_member` when `member` is not the session's member, 429 `limit_shopping` (`LIMIT_SHOPPING_PER_DAY` changes per group and day).

### Pantry (ticket 094, ADR 042)

`GET groups/{id}/pantry/` → `{revision, items[], products[], typical[]}`. `items`: one per pack that is there (`little` = little left, only without an amount; `best_before` only when somebody typed it; `touched_on` null = nobody has changed or confirmed it).
`products`: those somebody marked (`food` true, false or null = nobody said; `always_have`). `typical`: typical days per section and place, for an estimate made by the app. Rows of the shopping list and suggestions have `food` and `place` (the usual one).

Changes go through `POST groups/{id}/shopping/changes/` as well; the answer's `pantry` is the pantry after them, or null when none of them can have touched it.

| Change | |
|---|---|
| `finish` {items, on?, put?} | `put`: `[{item, items, name, amount_milli?, unit?, place?, best_before?}]`, the lines that go into the pantry. An entry arrives only for rows this change has just finished, and only if the product is food |
| `put` {item, name, amount_milli?, unit?, place?, best_before?, on?} | a pack typed by hand |
| `used_up` {items, item, on?} | `item` is the id of the list's row, should an "always have" product go back on the list |
| `relist` {items, item} | puts a used-up product on the shopping list, once per pack |
| `back`, `pantry_remove`, `seen` {items} | undo of `used_up` and `pantry_remove`; typed by mistake; "still there" |
| `left` {items, amount_milli?, unit?, little?, on?} | what is left |
| `opened` {items, opened_on, on?} | `opened_on` null = not opened |
| `pantry_edit` {items, name, amount_milli?, unit?, little?, place?, best_before?, on?} | `gone` when no pack is there any more |
| `product` {name, food?, always_have?} | a mark for the group; `food: false` also takes its packs out |

- `on` is the day on the phone; more than 60 days ago or later than tomorrow, the server takes its own. `place` is sent only when somebody chose it: it is remembered for the product.
- Refused besides the codes above: `invalid_place`, `not_food` (marked by the group), `pantry_full` (500 packs, only for `put`).

### Reading a receipt (ticket 095, ADR 043)

`/api/me` `ai`: null = not for this person (no key, not switched on by the operator, a guest, a demo), else `{agreed}`.

| Route | |
|---|---|
| `POST ai/consent` `{version}`, `DELETE ai/consent` | 204. Agree to the text, take it back. 409 `ai_consent_needed` for an older version. Accounts only |
| `POST groups/{id}/expenses/{eid}/receipts/{public_id}/read` | reads a stored photo |
| `POST groups/{id}/pantry/readings/` | multipart `file`, one photo up to 10,485,760 bytes; it is read and not kept |
| `POST groups/{id}/pantry/readings/{uid}/confirm` | `{on?, put: [{item, name, items?, amount_milli?, unit?, place?, best_before?, food?, line?}], finish?: [row ids]}` → `{already, list, pantry}`. For every member; costs nothing |

- **A reading:** `{uid, already, lines: [{printed, name, amount_milli, unit, food, sure, section, place}], differs}`. The same photo (the same bytes after the server has cleaned it) is read once per group; then the stored result comes back. `lines` is empty 30 days later.
- `already`: it was confirmed before, by anybody. Confirming it again adds nothing.
- `differs`: `{receipt_cents, expense_cents, currency, receipts}` when the total is another one than the expense as it was typed, in the same currency; else null. Nothing is changed.
- `put`: `items` are rows of the shopping list that this line is: they are finished, and the line comes home only when this request finished at least one of them. `line` is its number in the reading; a name that was corrected is used the next time. `food: true` also takes back a "not food". `finish`: rows that are done and do not go home.
- **Refused:** 403 `ai_off`; 409 `ai_consent_needed`, `pantry_off`, `reading_running` (ask again in a few seconds); 429 `ai_month_limit`, `ai_day_limit`; 503 `ai_busy`; 504 `ai_timeout`; 502 `ai_failed`, `ai_answer_unusable`; 400 `only_photos`, `receipt_too_long`, and the codes of receipts for a file that is none. After each of them nothing has changed.
- `confirm` refuses the whole with `pantry_full`, `invalid_name`, `invalid_amount`, `invalid_place`, `client_id_used`.

### Meals (ticket 096, ADR 044)

For every member of a group with the pantry on; only asking needs `/api/me` `ai` and the agreement. Every answer is the whole page after the change, worked out from the pantry as it is now.

| Route | |
|---|---|
| `GET groups/{id}/meals/` | `{basics, never, diet, dislikes, at_home, past, kept, asking, round, favourites, plan}`. Never a call |
| `POST groups/{id}/meals/rounds/` | `{id, people 1–12, meal, minutes 15, 30, 60 or null, buy 0 or 3, language}`: asks Claude. When `round.again` is true, send the same body once more |
| `POST groups/{id}/meals/rules/` | `{kind: basic, never, diet or dislike, name, on}`: one word |
| `PATCH groups/{id}/meals/{uid}/` | `{favourite?, not_this?}`; `not_this` keeps it away for 30 days |
| `POST groups/{id}/meals/plan/` | `{id, meal, day}`: today or one of the next six days. The same id moves it |
| `DELETE groups/{id}/meals/plan/{uid}/` | takes it off the plan |
| `POST groups/{id}/meals/{uid}/cooked` | `{after, on?, used: [{packs, amount_milli, unit} or {packs, left: little or none}]}` → `{already, list, pantry, meals}` |

- **An ingredient's `result`:** `home`; `basic` (one of the group's basics); `short` (not enough); `kept` (promised to the planned meal `kept_for`); `missing`. The last three have to be bought, `lacks_milli` of it. `missing` of a meal counts products, `can_cook` = none is missing and no "never use" word (`forbidden`) is in it.
- `soon`: the "use soon" products of a meal. `nearest`: it did not fit, and needs the fewest things. `round.short`: fewer than two ideas fit. `round.left_out`: how many were dropped, and why.
- `past`: packs that no idea uses, because a typed date is over. `kept`: what the plan keeps; `amount_milli` null = all of it. `at_home` 0 = there is nothing to ask with.
- **`cooked`:** `after` is the meal's `times_cooked` when the screen was opened. Two phones with the same number are one cooking: the second gets `already: true` and nothing changes. `used` is the amount that was taken, not what is left. `uses` of a meal has the packs and the expected amounts.
- **Refused:** the codes of Claude above (`ai_…`); 409 `pantry_off`, `pantry_empty`, `round_running` (somebody in the group is asking), `too_many_rules` (100 per kind), `other_number` (`after` is too high); 400 `invalid_day`, `invalid_name`, `invalid_amount`; 404 for a meal of another group. After each of them nothing has changed.

## Paying and reminding (ticket 083, ADR 038)

| Route | |
|---|---|
| `GET account/payment-details` | mine: `{revolut, wise, paypal, iban, iban_holder}`, `""` = not entered. Accounts only |
| `PATCH account/payment-details` | the fields that change, and `password` (or `id_token` for an account with Google). `wrong_password`, `google_reauth_required`, `google_mismatch`, 429 after 20 wrong passwords an hour; `invalid_payment_name`, `invalid_iban`, `invalid_iban_holder`, `iban_holder_required`; 502 `email_send_failed` = nothing was changed. One mail to the owner per change |
| `GET groups/{id}/pay/{member}/` | only while Balances suggests a payment from me to that member, else 400 `no_debt`: `{to_member, name, amount_cents, currency, after, services: [{service, name, url, amount_in_link}], bank: {iban, holder, reference, qr} \| null}`. `url` null = copy the name. `qr` = rows of 0 and 1 without margin, null when no code can be made. Never kept on the device |
| `POST groups/{id}/pay/{member}/paid` | `{amount_cents, after, date}`, `after` as received. 201 recorded, 200 = it was recorded already (same row). 409 `payment_amount_differs`, `payment_undone`, `payment_recorded_meanwhile` |
| `POST groups/{id}/members/{member}/remind` | a push to somebody who owes me (`no_debt` otherwise): `{sent}`; false = it reached no device and does not count. 409 `reminded_recently` within 72 hours, per person reminded and group |

The setting `reminders` of `notifications` turns the last one off.

## Push notifications (ticket 033)

Profiles only (a guest session gets 401 `not_authenticated`). `GET /api/me` has
`push_public_key`: the VAPID public key, or `null` when push is not configured (then the
frontend hides the section and `POST push/subscriptions` answers 404 `push_disabled`).

| Route | Body | Answer |
|---|---|---|
| `GET notifications` | | `{expenses, payments, weekly, budgets, prices}` booleans; defaults all `true` except `weekly` |
| `PATCH notifications` | any subset, JSON `true`/`false` only | 200 with all five; 400 `invalid_request` for anything else (`"yes"`, `1`, `null`) |
| `POST push/subscriptions` | `{endpoint, keys: {p256dh, auth}}` | 201 `{}`; upsert on `endpoint` (the same browser registered by someone else moves to them); 400 `invalid_request` unless `endpoint` is `https://` on the default port at `fcm.googleapis.com`, `updates.push.services.mozilla.com`, `*.push.apple.com` or `*.notify.windows.com` |
| `DELETE push/subscriptions` | `{endpoint}` | 204; deletes only the caller's own row (unknown or someone else's: 204, nothing changes) |

Push payload `{title, body, url, tag}`; `url` is always a same-origin path:
- expense added (only `POST groups/{id}/expenses/`): title = group name, body
  `"<who used the app> added <description> <amount>"` with the group-currency amount and no
  currency code (`42.10`), url `/g/{id}/expenses#expense-{eid}`; every profile in the group except
  the one who added it;
- payment (only `POST groups/{id}/settlements/`): `"Ann paid Bea 20.00"` (prefixed
  `"Cyd recorded: "` when a third member recorded it), url `/g/{id}/balances`; payer and receiver,
  except whoever recorded it;
- budget alert: `"Food and drink › Groceries: 82% of 400.00 used"` / `"… is over budget by 12.30"`,
  url `/g/{main}/insights`; once per (person, budget, month or year, state), and going straight over
  sends only the over alert. 071: `"Your budget, …"` for a personal one, sent to its owner only; `"… of 2,400.00 for 2026 used"` for a yearly
  one; with a carried amount `"… (limit 400.00, −62.35 carried from November)"`. Expenses entered after the month they are dated in had ended never
  cause one, nor does a carried overspend before anything is spent in the month (ADR 029);
- price change of a tracked payment (066): `"Netflix: 11.99 → 13.99 since November, +24.00 a year"`, url
  `/g/{id}/recurring#sub-{s}`; people with a share in the newest payment or who paid it, once each, and only
  when the expense was entered after tracking began and in the last 7 days;
- weekly (Mondays): `"Last week 312.40 · most on Food and drink 120.00 · budgets: 3 ok, 1 almost
  used, 0 over"` — Insights' Home figures (trips spread) for last Monday–Sunday; budgets for the
  month of that Sunday. Once per person per ISO week.

# Frontend

`vite dev` (port 5173) and `vite preview` (port 4173) both proxy `/api` to Django with `changeOrigin: false`.
The e2e backend listens on 8001 and must be reached as `localhost`, never `127.0.0.1`, or Origin and Host differ
and CSRF fails. `E2E=1` is the browser-test mode (see `docs/e2e.md`); it is refused unless the database name ends
in `_e2e`.


## Groups list (ticket 056)

- **Type** `kind`: `home` for anyone's main group (a group made or joined as main, or made main
  later with `make-main`; the old main keeps its kind); otherwise a new group is `other`. The
  default rule `services/groups.py:default_kind` (main → `home`; live expenses spanning ≤ 60 days
  inclusive → `trip`; else `other`) ran once for existing groups (migration `ledger 0017`) and runs
  after a Splitwise import (API, CSV and `import_splitwise`) into a group with no live expense
  before it; a group already in use keeps its kind. Edited with `PATCH groups/{id}/`.
- **Sections** (`section` on each row): `main` = the caller's main group; `hidden` = hidden by the
  caller and still hidden (below); `active` = not settled, or its last activity or its creation
  date is within 60 days of Rome today (future dates count); else `settled`. A settled trip that is
  finished (`finished_from` ≤ Rome today, 082) is `settled` at once. The client groups rows
  by it and filters on `kind`, `years`, `settled`, `has_my_personal` and the name; the main group is
  never filtered out.
- **Hide** (`ledger.GroupPreference`, one row per person and group, `hidden_at` cleared on unhide,
  deleted with the profile): a group counts as hidden while it is settled AND no expense or
  settlement of it was created or deleted after `hidden_at`. Anything new brings it back by itself;
  nothing is written when it does. Hiding again sets a new `hidden_at`.

## Solo groups (ticket 036)

A group with **exactly one member** (placeholders and guests count) is a personal tracker. It is
computed from the member count, never stored: `is_solo` on every `GET groups/` row and on
`GET groups/{id}/`. Every new group is solo until a second member joins or is added; members are
never removed, so a group never goes back. Existing one-member groups became solo on deploy;
nothing was rewritten.

- `POST expenses/` takes `description`, `amount_cents` (or the foreign fields), `date`,
  `category` (+ `notes`). The payer is the only member, one split owed = amount,
  `split_type="personal"`. Any of `payer_member`, `preset`, `params`, `payers`, `splits`,
  `split_type` → 400 `solo_group_no_split` (refused, not ignored).
- `PATCH expenses/{eid}/`: the same keys → 400 `solo_group_no_split`. An edit that **changes the
  amount** (an `amount_cents`, a new original amount, or a date change that re-converts a foreign
  expense) writes one payer and one split on the only member = the new amount and sets
  `split_type="personal"`, whatever the stored type (ADR 007). Other edits keep the stored type.
- `GET balances/` → 200 `{currency, nets: {}, transfers: [], members: []}`; `GET settlements/`
  → 200 `[]`. `POST settlements/`, `DELETE settlements/{sid}/`, `GET summary/` and
  `POST move-to-home` → 400 `solo_group`.
- `POST recurring/`: `payer` and `split_type` are not required (in any other group they still
  are); `payer`, `split_type` or `split_params` in a solo body → 400 `solo_group_no_split`. The
  rule is `personal` on the only member and **stays personal** after the group becomes shared.
  `PATCH recurring/{rid}/` refuses the same keys.
- Bank review: `resolve` with `decision=shared` → 400 `solo_group_no_split`; `personal` (the
  page's "Add") and `skip` work. `GET bank-rows/` returns every suggestion with
  `decision="personal"` and `category_splits: {}`.
- Splitwise CSV: a file with **one** person column imports every non-payment row with a cost as
  that person's `personal` expense (any target group; ADR 006 addendum for the ids). The person
  must be matched (`has_amounts` is true for them).

## Splitwise CSV import (ticket 035)

Both endpoints take `multipart/form-data` and require a signed-in **profile** member of the
group. A guest session gets 401 `not_authenticated`; a non-member gets 404. The service is
`importers/splitwise/csv_import.py`. It is stateless, so the client sends the file with every
call (2 MiB at most: `file_too_large`).

Fields:
- `file`: the CSV.
- `people` (optional): a JSON string `{"<Splitwise name>": <member id> | {"profile": <id>} |
  "new" | "ignore"}` (accounts: see "Matching people to accounts (050)" below). Without
  `people`, `file.people[]` is `{name, has_amounts, suggested_member_id, suggested_profile_id,
  suggested_new, remembered}`: an earlier import's match (`remembered: true`) wins over the
  exact-name member match.
- `date_order` (optional): `dmy` or `mdy`, used only when the file's dates are ambiguous
  (default `dmy`).
- `accept_deleted` (optional): `true`.
- `personal` (optional, 045): a JSON string `{"<CSV line>": "<Splitwise name>" | "skip"}`
  deciding the rows someone paid for themselves (every person 0.00 in a file of two or more
  people). Keys must be such rows' file lines; a name must be a person matched to a member or
  `new`. An explicit choice wins over a marker.
- `markers` (optional, 045): a JSON string `{"<Splitwise name>": {"text": "<≤ 50 chars>", "at":
  "start" | "end"}}`. Absent = the marker rule is off. Case-insensitive, surrounding spaces
  ignored; a row matching exactly one person's marker goes to that person and is stored without
  the marker; two people matching, or nothing left after the marker, = unresolved. Markers only
  apply to those zero-net rows.

- `POST groups/{id}/splitwise-csv/preview` returns 200, and never writes.
  - Without `people` it returns only `file`: rows, `date_from`, `date_to`, `currencies`,
    `decimal`, `date_format`, `date_ambiguous`, and `people` as `[{name, has_amounts,
    suggested_member_id}]`. The suggestion is the member whose display name is exactly the
    Splitwise name.
  - With `people` it adds:
    - `counts`: `{expenses, payments, skipped: {existing, zero_cost, no_effect,
      personal_skipped}, personal: {total, by_marker, by_hand, skipped, unresolved}, adjusted,
      foreign, unknown_categories}`. `expenses` excludes personal rows; `personal` counts only
      zero-net rows not imported before; `no_effect` is now only an all-zero Payment row;
    - `rows`: the first 20 file rows, each with `kind`, `status` (`new`, `existing`,
      `zero_cost`, `no_effect`, `personal_skipped`, `unassigned`), payers/splits by name, and
      `flags` (`foreign`, `adjusted`, `unknown_category`, `personal`);
    - `table` (053): **every** file row in the shape shared with the API route (below), derived
      from the same row bodies as `rows`;
    - `personal_rows`: every zero-net row not imported before, `{line, date, description,
      stored_description, amount_cents, currency, category, assigned_to, how (marker | hand |
      null), skipped, ambiguous}`;
    - `balances`: one entry per person and currency;
    - `only_ours`, `deleted_here`, `errors` (with line numbers), `can_import`, `refusal_code`
      and `refusal`.
- `POST groups/{id}/splitwise-csv/import` returns 201 `{batch_id, created_expenses,
  created_payments, created_personal, skipped, adjusted, members_created}`; `created_expenses`
  excludes the personal rows, `skipped` includes `personal_skipped`. Re-uploading the same file is a 201
  with created 0.

Balance check (`balances[].status`), per person in the group currency:
- `file_cents`: the file's Total balance row.
- `ours_cents`: the group's live CSV-imported rows plus the rows about to be created. Manual,
  recurring and bank rows never count.
- Statuses:
  - `ok`: equal.
  - `ok_adjusted`: equal after one-cent Splitwise rounding fixes. The cent goes on the owed
    side of the lowest member id among that row's owers.
  - `deleted_here`: differs exactly by rows of this file deleted in the app. It imports only
    with `accept_deleted`.
  - `diff`: refuses.
  - `not_compared`: a foreign currency.
- `whole_group_cents` is set only when the group also holds non-Splitwise rows. It is
  `net_balances` plus the new rows, and is not compared.

Refusal codes (preview `refusal_code`; import 400):
- `unmapped_person`, `map_not_one_to_one`, `member_not_in_group`, `name_taken` (a "new" name
  that is already a member), `invalid_display_name`;
- `bad_splitwise_rows` (see `errors`);
- `file_total_mismatch` (the file's rows do not add up to its own total row);
- `rows_not_in_file` (rows imported earlier that this file does not contain: edited or deleted
  in Splitwise, a person matched differently, or an older export);
- `balance_mismatch` (names the people);
- `deleted_rows_not_accepted`;
- `personal_rows_unresolved` (045: a row someone paid for themselves has no person and is not
  skipped; Splitwise's export does not say who paid it, and nothing is guessed).

A bad `personal` or `markers` value (not a JSON object, a line that is not such a row, a person
not matched, `at` not start/end, text over 50) is a 400 `invalid_request`.

File-level 400s, raised on both endpoints:
- `splitwise_csv_format`;
- `currency_mismatch` (the group's currency is not in the file);
- `file_too_large`.

`splitwise_api_import_present` (the group already holds a Splitwise import made with an API key,
019/046) is a **preview refusal** since 046, no longer a file-level 400: the preview body has
`other_route_present: true` and the import refuses with that code unless the form field
`accept_other_route=true` is sent (the page's "Import anyway" checkbox). Both routes' ids differ,
so confirming counts the same history twice.

Two concurrent imports are serialised by a lock on the group row. The second one creates
nothing: a 201 with created 0, or `name_taken` if it asked to add a person the first one already
added. A uniqueness race that slips past the lock is a 409 `import_conflict`.

Row ids: `docs/adr/006-splitwise-csv-row-ids.md`.

## Splitwise API import (046)

`importers/splitwise/api_import.py`, page `/import?source=splitwise-api` (058; `/import/splitwise` redirects). Profile only: anonymous and guest
sessions are 401 `not_authenticated`. All four routes are **POST** and need the header
`X-Splitwise-Key: <the user's Splitwise API key>`. Each request uses the key once and nothing
stores it (`docs/adr/013-splitwise-key-per-request.md`). A missing or blank header is 400
`missing_api_key`.

| Route | Body | Returns |
|---|---|---|
| `POST splitwise/groups/` | `{}` | 200 `{me: {id, name}, groups: [{id, name, members: [{id, name}], imported_into: [{group_id, name}], imported_elsewhere}]}`. Group 0 ("Non-group expenses") is left out. `imported_into` lists only your own groups; `imported_elsewhere` never names the other group |
| `POST splitwise/stats/` | `{splitwise_group_id}` | 200 `{id, expenses, payments, deleted, first_date, last_date, currencies: {code: rows}, suggested_currency, people: [{sw_user_id, name, has_amounts, is_me}]}` |
| `POST splitwise/preview/` | see below | 200 preview; never writes |
| `POST splitwise/import/` | see below | 201 `{group_id, group_name, batch_id, created_expenses, created_payments, skipped, adjusted, members_created: [{id, display_name}], accounts_added: [{id, display_name}]}` |

Preview and import body: `{splitwise_group_id, target, people, accept_other_route?}`.
- `target` is `{"group_id": n}` (one of your groups; anything else is 404 `not_found`) or
  `{"new": {"name": 1–100 chars, "currency": "EUR"}}`. A new group is created by the import and
  linked to your Home (006), unless you have no Home.
- `people` maps each Splitwise user id (as a string) to `"me"`, a member id of the target,
  `{"profile": <id>}` (an existing account, 050, below), `"new"` (adds a placeholder with the
  Splitwise name, 017) or `"ignore"` (only for someone without amounts).

Preview body: `{splitwise_group_name, target {group_id|null, name, currency}, counts {expenses,
personal, payments, foreign, deleted_skipped, zero_cost_skipped, existing, unknown_categories,
adjusted}, unknown_category_names, rows (first 20 to create, oldest first: sw_id, kind, date,
description, category, unknown_category, amount_cents, currency, original_amount_cents,
original_currency, paid_by, paid_to), balances [{name, currency, splitwise_cents, ours_cents,
ours_currency, status: ok|ok_adjusted|diff|not_compared, explain}], errors (first 20), other_route_present, can_import,
nothing_new, refusal_code, refusal, imported_into, rates_missing, home_rates_missing, table}`.

`table` (053, both routes): every row, `{ref (CSV line or Splitwise id), date, description,
category, amount_cents, currency, original_amount_cents, original_currency, converted, status:
shared|personal|payment|skipped, skip_reason (existing, zero_cost, no_effect, personal_skipped,
unassigned, deleted; null unless skipped), payers [{name, cents}], shares [{name, cents}]}`.
Amounts are in the group currency except a skipped row's (its own cost and currency). `shares`
are the owed cents the import writes (a payment: who received it). The desktop preview table
reads it; the phone keeps `rows`.

**Rates (049).** Before mapping, the preview and the import download the rates their rows lack
(at most 30 s per request, `docs/adr/014-rate-sources.md`). Still missing → refusal
`rates_missing` (checked once the people choices are valid, before the rows are mapped) with
`rates_missing` / the error's `data.missing` = `[{currency, from, to, days}]`. Answer it by
sending `manual_rates: [{currency, from, to, rate}]` with the preview and the import: `rate` is
units of that currency per 1 EUR as a decimal string (≤ 8 decimals, > 0, < 10^10), `currency`
not EUR, `from <= to`; anything else is 400 `invalid_manual_rate` naming the entry. A typed rate
applies only to the missing days inside its range; the import stores them as `manual` rows in
its transaction. `home_rates_missing` (same shape) lists days of a non-EUR group currency that
Home analytics will lack; it never blocks the import. The CSV route (`splitwise-csv/preview|import`)
has the same fields; there `manual_rates` is a JSON-list form field.

`ours_cents` is what the target **will** hold over this Splitwise group's rows: the rows it already
holds plus the rows about to be created. Lines in currencies other than the target's are
`not_compared` (converted at that day's rate). `splitwise_cents` is in `currency`; `ours_cents` is
always in `ours_currency`, the target's currency (051).

**Why a foreign line differs (051).** `explain` is null on compared lines and on a
`not_compared` line whose shown difference is 0; otherwise, for member m and line currency X
(group currency G), with `ref(c)` = c converted at X's rate on the latest date of any Splitwise
row in X:
- `shown_diff_cents` (G) = `ours_cents − ref(splitwise_cents)`;
- `in_currency_cents` (X) = `splitwise_cents` − m's Splitwise `paid_share − owed_share` over the
  X rows the target will hold;
- `rows` [{sw_id, date, description, currency_code, cost_cents, own_cents, x_cents, why,
  held_by}], oldest first: X rows touching m that the target will not hold (`why`
  `held_elsewhere`, `held_by` = your group that holds it or null for someone else's;
  `deleted_here` = held by the target but deleted there), `x_cents` = `own_cents` = m's paid −
  owed; and rows in another currency that Splitwise marks as a currency conversion
  (`creation_method == "conversion"`, held or pending), `why` `conversion`, `own_cents` in the
  row's currency, `x_cents` null (Splitwise gives no X amount). Deleted and zero-cost rows are
  never listed (they are in neither balance);
- `unexplained_cents` (X) = `in_currency_cents − Σ x_cents`, always;
- `rates_cents` (G) = `shown_diff_cents + ref(in_currency_cents)`.

So `Σ x_cents + unexplained_cents == in_currency_cents` and
`shown_diff_cents == rates_cents − ref(in_currency_cents)`. The explanation never refuses: the
line stays `not_compared` and the import is unchanged (the CLI checks print as before).

Refusals, in order; the first one wins, and any of them makes `can_import` false. The import
answers the same code as a 400.
`unmapped_person`, `map_not_one_to_one`, `member_not_in_group`, `name_taken`,
`invalid_display_name`, `rates_missing` (049), `bad_splitwise_rows`, `rows_in_other_group` (another
Sharelo group holds rows of this Splitwise group; when it is one of yours, the message says
"Already imported into <name>" and `imported_into` / the error's `data.imported_into` name it),
`csv_import_present` (the target holds a CSV import; send `accept_other_route: true` to import
anyway), `balance_mismatch`, `balance_not_comparable` (Splitwise has a non-zero balance and none
of the non-zero balances is in the target currency), `nothing_to_import` (a new target with
nothing to create). Re-importing into the group that holds the rows is allowed: it answers 201
with `created 0`.

The import first fetches everything from Splitwise with no transaction open. Then, in **one
transaction** with no network call, it creates or locks the group, adds the new people, runs
every refusal again with the real ids, writes, and checks the balances in the database once
more (`import_write_mismatch`, which rolls everything back, the new group included). Two imports
racing on the same Splitwise group: one wins, and the other is 409 `import_conflict` or 400
`rows_in_other_group`.

Splitwise's own answers: a wrong key is 400 `splitwise_key_invalid` (not 401, because our 401
means "sign in to Sharelo"); 429 `splitwise_rate_limited` with `data.retry_after_seconds`
(integer or null); 403 is 502 `splitwise_forbidden` ("Splitwise refused the request (403)";
the server log keeps the first 120 characters of Splitwise's answer, key redacted, 048); 404 is
`splitwise_group_not_found` only on a call that names a group (`get_group`, `get_expenses`),
on any other call it is 502 `splitwise_unavailable`; anything else, or no answer, is 502
`splitwise_unavailable`. Nothing is written in any of these cases. Every request carries
`User-Agent: Sharelo/<commit[:12] or dev> (+https://github.com/Kamran-ov/sharelo)` and
`Accept: application/json`: Splitwise's edge answers 403 to urllib's default User-Agent.

Behind Cloudflare a request longer than about 100 s comes back as a 524 while the server may
still commit. So the page treats a 524, a network error or a non-JSON answer to Import as "may
have finished" and offers Preview again (`lib/splitwiseApi.ts:importFailureText`).

## Matching people to accounts (050)

Both Splitwise routes accept the choice `{"profile": <profile id>}`: "this Splitwise person is
that Sharelo account". Decision: `docs/adr/015-import-adds-accounts.md`.

- Only an account you already share at least one group with can be chosen. Anything else — a
  stranger, an id nobody has — is **400 `profile_not_shared`** with the same message, on preview
  and import alike, and nothing is written. Any other object (`{"profile": true}`,
  `{"profile": "3"}`, an extra key, `{}`) is 400 `invalid_request`.
- An account already in the target resolves to its member. Your own account is you.
- Otherwise the import adds a member with that profile and its display name (a join's member,
  006's link rule: linked into that person's Home when they have one). The name must be free in
  the target, else the refusal `name_taken`; two people on one account is `map_not_one_to_one`.
  The import answers `accounts_added: [{id, display_name}]`; `members_created` stays the
  placeholders only.
- Every successful import remembers who each person was matched to, per importing profile:
  the API route by Splitwise user id, the CSV route by the folded Splitwise name
  (`importers.SplitwisePersonMap`). A member with a profile is remembered as that profile, any
  other member and every new person as the name. A refused import remembers nothing.

`GET splitwise/people/[?group=<id>]` (profile only: 401 otherwise; `group` must be one of your
groups, else 404; no Splitwise key) → `{accounts: [{profile_id, display_name, via_group}],
remembered: [{splitwise_user_id, member_id, profile_id, new}]}`. `accounts` are the profiles you
share a group with (never an email; `via_group` = the first group you share, to tell two people
of one name apart). `remembered` resolves your API-route memory against `group` (omitted = a new
group): a member there, else the account if still shared, else `new` for a remembered name;
exactly one of `member_id`, `profile_id`, `new` is set. A memory pointing at someone you no
longer share a group with is left out, and so is your own account outside a group.

## Categories (ticket 058)

Household categories: own ones belong to the caller's main group (ADR 018). Rules in
`ledger/services/categories.py`; views in `ledger/api/category_views.py`.

- `GET categories/[?group=<id>]` — the caller's tree: defaults in seed order, then own ones by
  name. Every node `{id, name, own, archived, hidden, foreign, icon, color}`; level-1 nodes carry
  `children`. Archived own and hidden defaults are **in** the list (flagged) so old rows keep their
  labels; `archived`/`hidden` on a child is also true when its parent is. `?group=` (members only,
  else 404) adds every category that group's live rows use and the caller cannot see, flagged
  `foreign` (label only). Pickers drop `archived`, `hidden` and `foreign`
  (`frontend/src/lib/categories.ts:pickerTree`); filters keep archived ones, marked.
- `POST categories/` `{name, parent?, icon?, color?}` → 201 node. Profile with a main group only
  (guest 401, no main group 400 `no_main_group`). `parent` must be a level-1 category the caller
  sees (default or own): otherwise `category_not_available`; under a hidden or archived parent
  `category_parent_hidden`; a level-2 parent `category_depth`.
- `PATCH categories/{c}/` — own: `{name?, icon?, color?, archived?}`; default: `{hidden}` only
  (renaming a default → 400 `category_not_own`; `hidden` on an own one → 400 `category_is_own`).
  Another household's category → 404.
- Names: 1–60 characters, unique among the siblings the household sees, compared lower-cased and
  without accents, archived and hidden ones included → 409 `category_name_taken`.
- `icon` ∈ `tag cart food home car bolt ticket heart paw gift plane book`, `color` ∈ `cat-1`…`cat-8`
  (tokens `--category-1…8`); blank = derived (the parent's, else the pre-058 icon).
- `GET categories/{c}/merge/?into=<t>` → `{expenses, rules, shop_rules, memories, defaults,
  budget: "move"|"drop"|"mixed"|null, left_out: [{group_id, name, expenses, shared_with}],
  source_after: "archived"|"hidden"}`. `POST categories/{c}/merge/` `{into, expected_expenses}` →
  `{moved_expenses, rules, shop_rules, memories, defaults, budget}`; a count that changed → 409
  `merge_preview_stale` with `data.expenses`, nothing written. The source must have no children,
  the target must be a pickable level-2 category ≠ source, else 400 `category_merge_invalid`.
  Scope: the household's own Home groups (ADR 018 point 5).
- Every other write that takes a category (expenses create/PATCH/bulk, recurring rules,
  budgets, category defaults, shop rules, bank resolve/resolve-chosen) answers 400
  `category_not_available` for another household's category, unless an edit keeps the row's
  current one.

## Unknown paths

Django serves the built SPA for every path that no route claims, except `api`, `admin` and `static`
(with or without a trailing slash). An unknown `/api/...` path is therefore a plain 404, never the
app shell.
