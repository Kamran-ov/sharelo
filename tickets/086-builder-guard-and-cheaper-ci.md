---
id: 086
title: Builder no longer stops on its own shell commands; CI runs only when there is something to check
status: in-review
risk: normal
depends_on: [087]
pr: 131
---

## Goal
Tickets 072, 074 and 075 stopped because one shell command wrote files or did several things at once and the cloud
session's permission check refused it. And CI ran on work that was not finished. Fix both in the repository, by
configuration and code, not by instructions.

## Scope
1. **Command guard**: a PreToolUse hook for Bash, committed in `.claude/settings.json` with its script. It rejects, with one
   sentence saying what to do instead:
   - writing files of the repository from the shell (redirects, heredocs, `tee`, inline Python or Node that writes files)
     -> "Use the Write or Edit tool. This is not a refusal, carry on."
   - `&` in the background, `nohup`, endless loops, `watch`, `tail -f` -> "Run it in the foreground, one command".
   Allowed: heredocs that feed another program (`gh`, `git commit -F -`, `psql`), `make`, code generators, `/tmp`.
   The hook only rejects; it never approves anything, and the existing deny rules stay.
2. **CI on ticket PRs** runs the full checks only while the PR has the label `result-review`. Before that, only the small
   detect job runs. A new push cancels the older run. Merging still needs green full checks on the current head.
3. **The same code is not tested twice**: after a squash merge, and for a release PR whose code already passed. State how it
   is proved that the code is the same; otherwise everything runs.
4. Images, cron-smoke, move-in, move-out and selftest run when files they depend on changed, and before a release if they
   have not passed on that code. Only `tickets/` or `docs/` changed: no backend, frontend or image job.
5. Small jobs that always run together become one, because every job is billed as whole minutes.

## Acceptance
- Hook tests: the commands of 072, 074 and 075 (rebuilt in the test) are rejected with the right sentence; 20 normal commands
  from the routine pass, among them `make test`, `git push`, `gh pr create` with a heredoc body (KEY).
- The REPORT shows one rejected command in a real cloud session, and that the builder carried on.
- A PR without `result-review` cannot be merged; with it and a backend error it cannot be merged either (KEY).
- A broken Dockerfile still stops a release.
- Billed minutes before and after for a ticket, a merge and a release: at least half.
