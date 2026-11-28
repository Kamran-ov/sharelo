# ADR 003 — One server behind a Cloudflare Tunnel, host-side auto-deploy, backups in `cron`

Date: 2026-11-28 · Ticket 024 · Status: accepted

## Context
Sharelo needs to run for real on one small VPS (Oracle Always Free Arm preferred, any €6 VPS as
fallback), on a subdomain of a domain already in Kamran's Cloudflare account, with nightly
backups that leave the server and automatic deploys when `main` changes.

## Decisions
1. **Cloudflare Tunnel, no host ports.** `deploy/compose.server.yml` adds `cloudflared`
   (`tunnel run`, token from `.env`) and removes the laptop's `8000:8000` with `ports: !reset []`
   (Compose ≥ 2.24). No service publishes a port; the provider firewall and `ufw` allow only 22.
   Because only cloudflared can reach gunicorn, Django may trust `X-Forwarded-Proto`
   (`SECURE_PROXY_SSL_HEADER`). Adding a port would make that header spoofable.
2. **Auto-deploy runs on the host from a systemd timer, not in the `cron` container.** The
   ticket's wording put it in `cron`. But `update.sh` rebuilds and recreates every container,
   `cron` included, so a deploy started there would kill itself before the health check and the
   rollback. It would also need the Docker socket and the repo mounted into a container, which
   is root on the host. Pull-based: no GitHub secrets, no inbound access.
3. **Backups run in the `cron` container** (supercronic, 03:30 UTC), with `pg_dump` 17 from the
   PostgreSQL apt repo (Debian's client is older than the server and would refuse) and
   `rclone`. Dumps go to the host dir `/var/backups/sharelo`, so they survive rebuilds. Remote
   retention is the bucket's lifecycle rule.
4. *(Superseded by [ADR 004](004-rollback-restores-db.md), ticket 025: a release that applied migrations is rolled back with its pre-deploy dump.)* **No automatic database restore on rollback.** It would discard writes made since the
   pre-deploy backup; migrations here are additive. The dump is kept for a manual restore.
5. **A commit that failed is not retried** until `main` moves (`/var/lib/sharelo/failed-commit`).
   Otherwise a broken release would back up, build and roll back every 10 minutes.

## Rejected
- Push-based deploy (GitHub Actions → SSH): needs an inbound port and a secret on GitHub.
- Managed database or a second service for backups: cost and moving parts for ~200 KB of data.
- Auto-deploy in `cron` with the Docker socket mounted: see 2.
