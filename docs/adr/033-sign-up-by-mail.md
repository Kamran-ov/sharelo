# ADR 033 — Sign-up continues with a mail, and the password comes after the click

Status: accepted (ticket 075). Replaces point 6 of ADR 005 where it speaks of `register`, and narrows "Google and an unverified account" of ADR 024.

## Every address gets the same answer

With email on, `POST auth/sign-up` answers `200 {}` for a free and a taken address and does the same work: one token, one lookup, one mail, sent after the answer. A free address gets a link, a taken one the notice from
043. A mail that fails is only logged, because showing it would tell the two apart. A test compares status, body, headers, cookies, the list of SQL statements, the mails and the password hashes of both cases.

`auth/register` refuses every address with `sign_up_by_mail` while email is on.

**Without email nothing changed**: sign-up asks for a password and says `email_taken` (Kamran, 2026-12-28). There is no inbox to continue in.

## The password is chosen after the click

If the first form asked for it, a stranger could enter somebody else's address with a password they know. The owner clicks "finish", and the stranger can sign in to that account. Now only the person who reads the inbox chooses it.
Because of this no password and no row about the person is stored while the mail is unanswered; only the hourly limit keeps a keyed hash of the address, for one hour. A mail scanner that opens the link creates nothing.

## The link carries the invitation and the guest names

The mail is often opened in another browser, whose session knows nothing. So the signed link (24 hours) holds the address, the name, the share token of the newest invitation that works, and the guest names with the time each was
taken. It is not encrypted: its holder could finish the sign-up and see the same.

Everything is checked again at the click:

- **The right to sign up**: the switch is open, the invitation still works, or a guest name is still held. Closing sign-up therefore also stops links already sent.
- **A guest name** comes along only if no account has it, its access was not ended, the time is still the same (a name given back and taken again has a new one), and a stored session still holds it.
- Then the name is taken out of every stored session. Without this a used link would bring the name back after the account was deleted, and so would the old browser (ADR 012).

An invited person who took no name lands on the join page and says who they are. Nobody is put into a group by themselves.

## What it costs

- One more step for every new person.
- Whoever reads the inbox of a mistyped address gets the guest name and the group's share token. Before, such an account could be taken over with "Forgot password". "Replace link" and "End access" are the remedy.
- `email_taken` after the click tells the reader of that inbox that the address has an account. They are its owner.
