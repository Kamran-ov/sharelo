# ADR 024 — Sign-in limits, unverified accounts, headers and logs

Status: accepted (ticket 067).

## Limits

- **Per account:** 20 wrong passwords an hour, in Postgres (`accounts.EmailRequest`, kind `login`), then 429 even for
  the right password. The same count covers sign-in, `/admin/login/` and the password asked for in Account. Unknown
  addresses are counted too, so the answer says nothing about who has an account.
- Someone can use this to block another person's password sign-in. Accepted: Google, "Forgot password" and open sessions
  keep working, and without a limit per account, guessing from many addresses never ends.
- **Per visitor:** 10 a minute for everything that signs in, 30 a minute for share links, IPv6 by /64. These stay in each
  gunicorn worker's memory (so up to twice as many, and forgotten at a deploy): they only slow a visitor down.
- Addresses are stored as an HMAC with `SECRET_KEY`, for one hour. `run_daily` prunes too.

- **Sign-up (084):** 5 an hour per address and per visitor, in Postgres, for all three ways: the mail (075), `auth/register` on a server
  without email, and a new account through Google. The last two count only when they worked, so weak passwords lock nobody out.

## Same work for every address

Sign-in hashes a password even without an account. The reset mail is sent in a thread after the answer
(`sharelo/background.py`): a restart in between loses it, and the person asks again. Nothing that must not be lost may
use that helper.

## Google and an unverified account

Anybody with a share link can register somebody else's address (since 075 only on a server without email, ADR 033;
accounts from before stay as they were). So when Google vouches for an address nobody ever
proved, the account keeps its data but loses its **password, sessions and push devices**. A verified account keeps all of
them. Finishing a password reset verifies the address, because the link went to that inbox. The cost: someone who
registered with a password, never verified and then uses Google must set a new password. The two cases look the same.

## What a new password ends

Other sessions (Django), push devices (they would go on showing names and amounts), and change-email links asked for
before it (they carry a keyed digest of the password hash).

## The share link

`Group.share_token` is a secret that can be replaced, never an identity. Groups are named by `id`;
`tests/test_share_token.py` lists every file that may read it.

## Headers

One policy for every answer, static files included (`sharelo/headers.py`). Scripts: our own files and Google's sign-in
client. Inline styles are allowed because Google's button writes a `<style>`; inline scripts are not. A new external script,
frame or image host needs a line there and in the test that spells the policy out. The interactive API docs load
scripts from a CDN and exist only with `DEBUG=1`.

## Logs

No address, token or key in a server log. One handler with one formatter (`sharelo/logs.py`) redacts the finished text,
tracebacks included. 500s are logged (Django's default drops them when `DEBUG=0`); 4xx are not. A server without a Brevo
key does not print mails; it says that one was not sent.
