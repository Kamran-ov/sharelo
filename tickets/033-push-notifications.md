---
id: 033
title: Push notifications — new expenses, settle-ups, weekly summary, budget alerts
status: in-review
risk: normal
depends_on: [029, 032]
pr: 45
---

## Goal
The installed app tells us when the other person adds an expense or records a payment, sends a
short weekly summary, and warns when a budget is almost used. Each person chooses what they
get.

## Scope
- Web Push with VAPID keys (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` in env;
  `pywebpush` on the backend; one module sends, tests stub it). Without keys the feature is
  hidden.
- `PushSubscription` model per device (profile, endpoint, keys, user agent, created_at,
  last_success_at); expired endpoints (404/410) are deleted.
- Settings → "Notifications": enable on this device (asks browser permission), toggles per
  type: someone else adds an expense in my groups; a payment involving me; weekly summary
  (Monday 08:00 Rome time: last week's total, biggest category, budgets state); budget reaches
  80% / goes over. Defaults: all on except weekly summary.
- Sending happens after the database transaction commits; the person who made the change never
  gets their own notification; guests get none.
- Service worker shows the notification and opens the right page on tap (expense, balances,
  insights).
- Weekly summary and budget checks run from the existing daily job (cron), idempotent per
  week / per budget-month-state.
- `docs/ops.md`: generate VAPID keys (one command), note that iPhone needs the app installed to
  the home screen (iOS 16.4+) for push.

## Out of scope
- Email notifications, quiet hours, per-group mute (possible later).

## Acceptance
- A adds an expense in Home → B's subscription receives one push with "A added Pizza 42.10"
  and a link to it; A receives nothing (KEY pair).
- A budget crossing 80% sends exactly one alert that month, even if the job runs twice; going
  over sends one more.
- Weekly summary sent once per week per subscribed person; numbers equal Insights for that week.
- Turning a toggle off stops that type; 410 response deletes the subscription.
- e2e (Chromium, push stubbed at the service-worker boundary): enable notifications in Settings,
  toggles persist; screenshots of the Settings section.
