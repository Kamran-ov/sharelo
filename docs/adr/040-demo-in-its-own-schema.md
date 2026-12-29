# ADR 040 — A demo is its own Postgres schema, and the landing page is decided by the server

Status: accepted (ticket 085). Changes ADR 001: `/` is no longer always the app's page.

## Every demo is a schema

- **`demo_<id>` holds a copy of all our tables.** While a request of a demo runs, `search_path` is this schema alone; Postgres adds only `pg_catalog`. Our code runs unchanged and finds only the demo's tables. A name that exists only in `public` is an error, never the real thing.
- **So what the ticket asks for is a property of the database and not a list of filters:** real groups and other demos cannot be named, the nightly jobs and the operator's page read `public`, `DROP SCHEMA … CASCADE` leaves nothing, and `pg_dump --exclude-schema='demo_*'` keeps demos out of the backups. Tables that later tickets add are copied and dropped without anybody
  thinking of it.
- **The extensions stay in `public`.** We reach them only through `public.sharelo_fold` and `public.sharelo_search_text` (032). A new query that uses `similarity()`, `%` or `unaccent()` without a schema fails in a demo.
- **No table about demos.** When it was made, a keyed hash of the network and the state of the migrations are the comment on the schema. They go with the demo and are in no backup. The cookie holds a random key, the schema's name its hash.
- **The household is made once a day through the services and then copied** (`demo_template_<day>_<state>`): making it takes seconds, a copy a quarter of one. Copies keep the names of indexes and constraints, because our code tells violations apart by name.
- **Ids start at 1,000,000,000**, so a small id of the real app is never by chance one of the demo's own.
- **A migration ends all demos:** the state in the comment no longer matches. Nothing has to be done at a deploy, except when a migration drops one of the two search functions: indexes of demos use them, and Postgres refuses. Such a migration first runs
  `DO $$ DECLARE s text; BEGIN FOR s IN SELECT nspname FROM pg_namespace WHERE starts_with(nspname, 'demo_') LOOP EXECUTE format('DROP SCHEMA %I CASCADE', s); END LOOP; END $$`.

## `/demo` in front of everything

The app under `/demo/…` talks to `/demo/api/…`. The demo's cookie is sent only there and the sign-in cookie is dropped there, so a demo and a real account can be open in one browser, and a real share link works while a demo is open. In the browser, storage, database, locks and channels have names of their own (`frontend/src/lib/demo.ts`, guarded).

## What a demo may do

`sharelo/demo/rules.py` lists every route and method as allowed or refused with its sentence; what is in neither is refused, and a test fails. The functions that send mail and pushes and download rates refuse inside a demo as well. `after_answer` refuses too: its thread would start in `public`. Callbacks after a commit run inside the view, so inside the demo;
that holds only while `ATOMIC_REQUESTS` is off, which a test pins. An answer that is written while it is sent is finished before the demo is left.

## The landing page

The server sends it only to people who are not signed in and hold no name in a group; the others get a redirect. A decision in the browser would show it for a moment. It is a page of its own, without the app and without the service worker. An iPhone keeps the old start address `/` of an installed app for ever, so the page's first script sends an installed app on.

## Rejected

- *A `demo` flag in the same tables:* `pg_dump` cannot leave out rows, every job and number would need the filter, and "nothing left" would be a list somebody has to keep complete.
- *One schema for all demos:* only the membership checks would separate visitors, and deleting would be a list again.
- *A second database or container:* `transaction.atomic()` and `connection` mean the default database everywhere in our code; a container needs memory and an address at Cloudflare.
- *`search_path = demo_<id>, public`:* a table missing in a demo would silently be the real one.
