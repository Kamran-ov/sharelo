# ADR 005 — Email: Brevo HTTP API, limits in Postgres, links from the request

Ticket 028 · status: accepted

## Decisions
1. **Brevo's HTTP API, not SMTP.** One module, `backend/accounts/email/brevo.py`, is the only
   code that calls Brevo (a test greps for the URL); `accounts/email/backend.py` wraps it as a
   Django email backend. No SMTP port has to leave the server, no new dependency (urllib), and
   tests stub one function. Without `BREVO_API_KEY` the console backend prints mails to the log
   (E2E: the file backend), so the app works with no email service.
2. **The 5-per-hour limits live in Postgres** (`accounts.EmailRequest`), not in Django's cache:
   the default cache is per gunicorn worker (2 workers → 10 per hour) and empties on every
   deploy. Rows carry a `kind` (`reset`, `verify`) so the two budgets never use each other up,
   store a sha256 of the address rather than the address, and are deleted after one hour.
   The existing 10/min `AuthThrottle` stays on the per-process cache (out of scope).
3. **Links come from the request's origin**, which Django validates against `ALLOWED_HOSTS`
   (on the server only `SHARELO_HOST`, https via the forced proxy header). Code without a request
   (`send_test_email`) uses `--origin` or `https://<first ALLOWED_HOSTS>` under `HTTPS=1`.
4. **Reset tokens are Django's** (`PASSWORD_RESET_TIMEOUT = 3600`): single use because the token
   hashes the password and `last_login`. A side effect: signing in after the mail also voids it.
   Other sessions end through Django's session auth hash; we do not delete session rows.
5. **Verification links are signed values** (`django.core.signing`, 3 days, bound to the
   address) and idempotent.
6. **Sending is synchronous.** A reset for an existing account takes a little longer (the Brevo
   call) than one for an unknown address. Accepted: with registration open, `register` already
   answers `email_taken`; a queue would need a worker this project does not have.
   *Changed since: the reset mail goes out after the answer (067, ADR 024). With email on, sign-up
   answers the same for every address (075, ADR 033); `email_taken` is left only without email.*
