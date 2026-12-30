# ADR 001 — One origin: Django serves the SPA

Status: accepted (ticket 015)

**Decision.** Django serves the built frontend. whitenoise answers real files (`sw.js`, manifest, icons,
assets) from `FRONTEND_DIST`; a catch-all `SpaIndexView`, appended last and excluding `api`, `admin`
and `static`, answers every other path with `index.html`.

**Why.** Session and CSRF cookies are same-origin, so there is no CORS and no cross-site cookie setting;
one container to run on a laptop and behind a tunnel; the service worker's scope is the whole app.

**Rejected.** An nginx container in front: a second image and config for no behaviour we need yet.
Revisit at the hosting step if a CDN is wanted.

**Consequences.** Replaced by [ADR 030](030-offline-adding.md) (ticket 073): offline the app starts from the precached shell. Still true: page
loads go to the network first, and the service worker's cache never holds an `/api/` answer.

**Ticket 085 ([ADR 040](040-demo-in-its-own-schema.md)):** `/` answers with the landing page for people who are not signed in and sends the others on to `/groups`.
The app under `/demo` is the same page with the same scripts.
