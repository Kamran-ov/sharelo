#!/usr/bin/env python3
"""Ticket 037: which CI jobs a change needs. The only copy of the path rules.

Used by the `detect` job in .github/workflows/ci.yml and, for `is_docs_path`, by the pytest
docs audit (backend/sharelo/pytest_docs_audit.py), so "docs-only" means the same thing in both.

    ci_paths.py --event pull_request --ref <ref> --diff-base <sha> --diff-head <sha>
    ci_paths.py --event push --ref refs/heads/develop --diff-base <before> --diff-head <sha>
    ci_paths.py --event workflow_dispatch --ref <ref> --paths "<newline list>"

Writes `docs_only=`, `images=`, `selftest=` (true/false) to $GITHUB_OUTPUT (stdout without it).
git runs here, not in a shell pipe: a failing diff exits non-zero and writes nothing, never an
empty list that would classify as "nothing to build".
"""

import argparse
import os
import subprocess
import sys

KEYS = ("docs_only", "images", "selftest")

IMAGE_PREFIXES = ("deploy/", ".github/workflows/")
IMAGE_FILES = {
    ".dockerignore",
    "docker-compose.yml",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/vite.config.ts",
    # Ticket 047: editing the cron smoke test runs it (job `cron-smoke` follows `images`).
    "scripts/cron-smoke.sh",
    # Ticket 068: the same for the rehearsal of a server move.
    "scripts/move-rehearsal.sh",
    "scripts/move_rehearsal_app.py",
}

SELFTEST_PREFIXES = ("scripts/", ".github/workflows/")
SELFTEST_FILES = {
    "Makefile",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/vite.config.ts",
    "frontend/scripts/vitest-one.mjs",
    "backend/pyproject.toml",
    "backend/conftest.py",
    "backend/sharelo/run_guard.py",
    "backend/sharelo/settings_test.py",
    "backend/sharelo/pytest_docs_audit.py",
}


def is_docs_path(path: str) -> bool:
    """A path a docs-only change may touch: a root *.md, docs/** except docs/design/**
    (the frontend design guard, `make icons` and test_emails read it), tickets/**."""
    path = path.removeprefix("./")
    if "/" not in path:
        return path.endswith(".md")
    if path == "docs/design" or path.startswith("docs/design/"):
        return False
    return path.startswith(("docs/", "tickets/"))


def _requirements(path: str) -> bool:
    return path.startswith("backend/requirements") and path.endswith(".txt")


def needs_images(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    if (
        name.startswith("Dockerfile")
        or path in IMAGE_FILES
        or path.startswith(IMAGE_PREFIXES)
    ):
        return True
    if "/" not in path and name.startswith("compose") and name.endswith(".yml"):
        return True
    return _requirements(path)


def needs_selftest(path: str) -> bool:
    if (
        path in SELFTEST_FILES
        or path.startswith(SELFTEST_PREFIXES)
        or _requirements(path)
    ):
        return True
    return path.startswith("frontend/tsconfig") and path.endswith(".json")


def classify(paths: list[str], event: str, ref: str) -> dict[str, bool]:
    paths = [p for p in paths if p]
    result = {
        "docs_only": bool(paths) and all(is_docs_path(p) for p in paths),
        "images": any(needs_images(p) for p in paths),
        "selftest": any(needs_selftest(p) for p in paths),
    }
    if event == "push":
        # develop/main run every gate once after a merge; images are always built on main.
        result["docs_only"] = False
        result["selftest"] = True
        if ref == "refs/heads/main":
            result["images"] = True
    return result


def changed_paths(base: str, head: str) -> list[str]:
    done = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        raise SystemExit(
            f"ci_paths: git diff {base}...{head} failed: {done.stderr.strip()}"
        )
    return done.stdout.splitlines()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    events = ["pull_request", "push", "workflow_dispatch"]
    parser.add_argument("--event", required=True, choices=events)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--diff-base")
    parser.add_argument("--diff-head", default="HEAD")
    parser.add_argument("--paths", help="newline-separated list instead of a git diff")
    args = parser.parse_args(argv)
    if args.paths is not None:
        paths = args.paths.splitlines()
    elif args.diff_base:
        paths = changed_paths(args.diff_base, args.diff_head)
    else:
        parser.error("give --diff-base or --paths")
    event = "pull_request" if args.event == "workflow_dispatch" else args.event
    result = classify([p.strip() for p in paths], event, args.ref)
    lines = "".join(f"{k}={'true' if result[k] else 'false'}\n" for k in KEYS)
    print(f"{len(paths)} changed path(s)", file=sys.stderr)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(lines)
    sys.stdout.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
