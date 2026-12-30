# ADR 034 — CI proves the same code once, and one commit status decides a merge

Ticket 086, 29 December 2026.

## Context

Every push to a ticket PR ran all checks, also while only the plan was there. After a squash merge the same files were tested again, and
again for the release PR and for the push to `main`. At the same time nothing in GitHub stopped a red PR from being merged.

## Decision

1. **A fingerprint says which files a run tested:** SHA-256 over mode, blob id and path from `git ls-tree -r`. `code` leaves the docs paths
   out, `all` has everything. `detect` records both as artifact names.
2. **The artifact is only the way to find the run. Whether a job passed is GitHub's own job result.** Only `success` counts, only from this
   repository (not a fork) and this workflow file. The workflow and `ci_paths.py` are part of `code`, so changing the rules proves nothing old.
3. **When in doubt, the job runs.** An API error, a lost artifact or one older than 14 days means "not passed".
4. **`gate` is a commit status, not a job.** GitHub counts a *skipped* required job as passed, so a job cannot hold a PR back. A job that
   fails on purpose would be red on every plan push and wake the builder. A status can say `pending`.
   The job that writes it is called `decide`: a skipped job named `gate` would stand beside the status and count as passed.
5. **When in doubt, the gate is not green.** It is `success` only when every needed job ended in `success`. Right before writing it, the PR is
   read again: still open, same head, label still there. A cancelled or crashed run leaves `pending`.

## Consequences

- The same files do not prove the same surroundings: base images, apt packages and the runner change without a commit. The 14 days limit
  that. To test the same code again: Actions → `ci` → Run workflow with `release`. A run started by hand never reuses an earlier pass.
- A PR from a fork gets a read-only token and cannot set the status. Its changes need a branch in this repository.
- Someone who may push to this repository could fake a fingerprint. They could also change the tests; this is no new power.
- The status blocks a merge only while `gate` is a required check in the rulesets (`docs/ops.md` "Merges wait for `gate`").

## Addendum: two backend parts, no job `images` (ticket 089, 30 December 2026)

- **`backend` is two jobs, `backend-1` and `backend-2`.** Each is remembered by its own name, so after a failure only that part runs again. The tests that
  read docs count as passed on a tree only when both parts passed on it. Two and not three: each part pays about a minute to start.
- **`images` is gone.** It built both architectures on x86, Arm in an emulator, in 6 to 10 minutes, and published nothing. `server` builds the same
  images on x86 and `move-in` on a real Arm machine, and both start them. What nobody checks any more is a build for Arm *on* x86; no server is
  built that way. If images are ever published from CI, that build is needed again.
- **A slow suite is not answered with minutes.** The limit of the backend jobs is 15, and one test over 30 seconds fails the run
  (`docs/testing.md` "Parts and slow tests").

## Rejected

- **Comparing commits or trees through the merge commit:** a squash merge has a new commit, and the tree also changes with the docs of another ticket.
- **The Actions cache as the record:** a cache written in a PR cannot be read from `develop`.
- **A list of "passed" files in the repository:** every entry would be a commit and change the tree it speaks about.
