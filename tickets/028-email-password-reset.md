---
id: 028
title: Email via Brevo — password reset and email verification
status: in-review
risk: risky
depends_on: [025]
pr: 40
---

## Goal
A user who forgets their password resets it from the login page by email, without Kamran
touching the server. Email addresses can be verified. Sending goes through Brevo's free tier;
with no key configured the app still works and prints emails to the log.

## Scope
- `EMAIL_BACKEND`: Brevo transactional API when `BREVO_API_KEY` is set (one small client
  module, the only place that calls Brevo; tests stub it), else Django's console backend.
  `EMAIL_FROM` (e.g. `Sharelo <no-reply@<domain>>`) from env.
- Password reset: `POST /api/auth/password-reset {email}` always returns 200 (never reveals
  whether an account exists); sends a link with Django's token generator, valid 1 hour, single
  use. `POST /api/auth/password-reset/confirm {uid, token, new_password}` with the normal
  password validators; on success all other sessions of that user are logged out.
- Pages: "Forgot password?" on login → email field → "Check your inbox" screen; link opens
  `/reset/:uid/:token` → new password twice → logged in.
- Email verification: after register (and for existing users from Settings) a "Verify your
  email" mail; `Profile.email_verified_at`. Unverified users can use the app normally; a small
  banner in Settings reminds them. Google sign-in counts as verified.
- Throttle: reset requests 5 per hour per email and per IP (uses `client_ip` from 025).
- Emails are plain, branded with the logo and tokens colours, in English; text + HTML parts.
- `docs/ops.md`: create the free Brevo account, verify the sender domain in Cloudflare DNS
  (SPF/DKIM records Brevo shows), set the two env vars, send a test with a management command
  `send_test_email <to>`.

## Out of scope
- Invitations by email, notification emails (033 covers push), other languages.

## Acceptance
- Reset for an unknown email → 200 and no email sent; for a known one → exactly one email
  with a working link (KEY pair).
- Token reused or older than 1 hour → 400 `reset_link_invalid`; correct token → password
  changed, other sessions ended (test with two clients).
- Without `BREVO_API_KEY` the email appears in the console log; with the stub, the Brevo client
  receives the right recipient, subject and link.
- 6th reset request within an hour → 429.
- e2e (screenshots): forgot password → check inbox screen; open the link from the captured
  email → set new password → logged in; old password no longer works.

## Notes
- Plan reference: "Build order → 7. Release" (email service Brevo free tier).
