#!/usr/bin/env python3
"""Which CI jobs a change needs, and whether it may be merged (tickets 037 and 086, ADR 034).
The only copy of these rules; the workflow .github/workflows/ci.yml only carries them out.

    ci_paths.py detect            which jobs to run for this event
    ci_paths.py gate              after them: may the pull request be merged?

`detect` and `gate` read the event as GitHub gives it (GITHUB_EVENT_NAME, GITHUB_EVENT_PATH,
GITHUB_REPOSITORY, GITHUB_TOKEN). `is_docs_path` is also the rule of the pytest docs audit
(backend/sharelo/pytest_docs_audit.py), so "docs-only" means the same thing in both.

Two directions of doubt, never mixed up: when it is not certain that the same code already passed,
the job runs; when it is not certain that everything passed, the gate is not green.
git runs here, not in a shell pipe: a failing diff exits non-zero and writes nothing, never an
empty list that would classify as "nothing to build".
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

LABEL = "result-review"
GATE = "gate"
WORKFLOW = ".github/workflows/ci.yml"

IMAGE_JOBS = ("server", "move-in")
# The parts of the backend tests, in order: job N runs `make test-backend PART=N/<how many>` (089).
BACKEND_JOBS = ("backend-1", "backend-2")
# Every job `detect` decides about. `docs` is not in a full run: the backend jobs include its tests.
JOBS = (*BACKEND_JOBS, "frontend", "docs", "selftest", *IMAGE_JOBS)

IMAGE_PREFIXES = ("deploy/", ".github/workflows/")
IMAGE_FILES = {
    ".dockerignore",
    "docker-compose.yml",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/vite.config.ts",
    # Ticket 047: editing the cron smoke test runs it (job `server`).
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
    "backend/sharelo/pytest_times.py",
    "backend/tests/parts.py",
}


# ---- the changed paths ----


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
    if name.startswith("Dockerfile") or path in IMAGE_FILES or path.startswith(IMAGE_PREFIXES):
        return True
    if "/" not in path and name.startswith("compose") and name.endswith(".yml"):
        return True
    return _requirements(path)


def needs_selftest(path: str) -> bool:
    if path in SELFTEST_FILES or path.startswith(SELFTEST_PREFIXES) or _requirements(path):
        return True
    return path.startswith("frontend/tsconfig") and path.endswith(".json")


def classify(paths: list[str]) -> dict[str, bool]:
    paths = [p for p in paths if p]
    return {
        "docs_only": bool(paths) and all(is_docs_path(p) for p in paths),
        "images": any(needs_images(p) for p in paths),
        "selftest": any(needs_selftest(p) for p in paths),
    }


def wanted(paths: list[str], release: bool) -> set[str]:
    """The jobs this change needs, before asking what already passed."""
    kind = classify(paths)
    if kind["docs_only"]:
        return {"docs"}
    if release:
        return set(JOBS) - {"docs"}
    jobs = {*BACKEND_JOBS, "frontend"}
    if kind["images"]:
        jobs.update(IMAGE_JOBS)
    if kind["selftest"]:
        jobs.add("selftest")
    return jobs


def remaining(jobs: set[str], passed_code: set[str], passed_all: set[str]) -> set[str]:
    """`jobs` without those that passed: on the same code, or for `docs` on the same whole tree."""
    backend = set(BACKEND_JOBS)
    left = jobs - (passed_code - {"docs"})
    if (backend & jobs) - left - passed_all:
        # A part passed on the same code, but with other docs: the tests that read docs run again.
        # Which part holds them does not matter.
        left.add("docs")
    if "docs" in passed_all or backend <= passed_all:
        left.discard("docs")
    if "move-in" in left:
        left.add("server")  # it takes the package that `server` makes in the same run
    return left


# ---- git ----


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"ci_paths: git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def changed_paths(base: str, head: str) -> list[str]:
    return [p for p in _git("diff", "--name-only", "-z", f"{base}...{head}").split("\0") if p]


def fingerprints(commit: str = "HEAD") -> tuple[str, str]:
    """(code, all): SHA-256 over mode, blob and path of every file; `code` leaves docs out."""
    code, everything = hashlib.sha256(), hashlib.sha256()
    for entry in _git("ls-tree", "-r", "-z", "--full-tree", commit).split("\0"):
        if not entry:
            continue
        everything.update(entry.encode() + b"\0")
        if not is_docs_path(entry.split("\t", 1)[1]):
            code.update(entry.encode() + b"\0")
    return code.hexdigest(), everything.hexdigest()


# ---- GitHub ----


class GitHub:
    def __init__(self):
        self.base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
        self.repository = os.environ["GITHUB_REPOSITORY"]
        self.token = os.environ["GITHUB_TOKEN"]

    def _call(self, path: str, body: dict | None = None):
        request = urllib.request.Request(
            f"{self.base}/repos/{self.repository}/{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(request, timeout=20) as answer:
            return json.load(answer)

    def get(self, path: str):
        return self._call(path)

    def set_gate(self, sha: str, state: str, description: str) -> None:
        run = os.environ.get("GITHUB_RUN_ID", "")
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        body = {
            "state": state,
            "context": GATE,
            "description": description[:140],
            "target_url": f"{server}/{self.repository}/actions/runs/{run}",
        }
        self._call(f"statuses/{sha}", body)


def passed_jobs(github, artifact: str) -> set[str]:
    """The jobs that succeeded in a run of this workflow, in this repository, on this fingerprint.
    The artifact only says which files a run had; whether a job passed is GitHub's own record."""
    found: set[str] = set()
    try:
        listed = github.get(f"actions/artifacts?name={artifact}&per_page=20")["artifacts"]
        for item in listed:
            source = item["workflow_run"]
            # A fork can upload an artifact with any name.
            if item["expired"] or source["head_repository_id"] != source["repository_id"]:
                continue
            run = github.get(f"actions/runs/{source['id']}")
            if run["path"].split("@")[0] != WORKFLOW:
                continue
            jobs = github.get(f"actions/runs/{source['id']}/jobs?per_page=100")["jobs"]
            found |= {job["name"] for job in jobs if job["conclusion"] == "success"}
    except Exception as error:
        print(f"ci_paths: {artifact} not usable ({error!r}); everything runs", file=sys.stderr)
        return set()
    return found & set(JOBS)


# ---- the gate ----


def needs_label(base: str, head: str, docs_only: bool) -> bool:
    """A ticket's pull request (claude/…), or anything that is not docs, needs the review label.
    A release (into main) does not: its code was reviewed ticket by ticket."""
    return base != "main" and (head.startswith("claude/") or not docs_only)


def verdict(required: set[str], results: dict[str, str]) -> tuple[str, str]:
    """Only a `success` counts: a needed job that was skipped or cancelled proves nothing."""
    bad = sorted(job for job in required if results.get(job) != "success")
    if bad:
        return "failure", "not passed: " + ", ".join(bad)
    return "success", "all checks passed on this code"


def confirmed(github, number: int, sha: str, label_needed: bool) -> tuple[str, str]:
    """Read right before writing `success`: statuses are last-write-wins, and the label or the
    head can change while the jobs run."""
    try:
        now = github.get(f"pulls/{number}")
        if now["state"] != "open" or now["head"]["sha"] != sha:
            return "pending", "the pull request changed while the checks ran"
        if label_needed and LABEL not in [label["name"] for label in now["labels"]]:
            return "pending", f"waits for the label {LABEL}"
    except Exception as error:
        print(f"ci_paths: cannot read the pull request again ({error!r})", file=sys.stderr)
        return "pending", "the pull request could not be read again"
    return "success", "all checks passed on this code"


def close_gate(github, pull: dict, label_needed: bool, required: set[str], results: dict) -> str:
    state, why = verdict(required, results)
    if state == "success":
        state, why = confirmed(github, pull["number"], pull["head"]["sha"], label_needed)
    github.set_gate(pull["head"]["sha"], state, why)
    print(f"gate: {state} — {why}")
    return state


# ---- the two steps of the workflow ----


def detect(github, event_name: str, event: dict) -> dict[str, str]:
    """The outputs of the `detect` job: `true`/`false` per job, the fingerprints to record, and
    whether the `decide` job has to follow."""
    out = {job: "false" for job in JOBS} | {"gate": "false", "code": "", "all": ""}
    pull = event["pull_request"] if event_name == "pull_request" else None
    if pull:
        # First of all, so that an older `success` on this commit cannot outlive a crash below.
        github.set_gate(pull["head"]["sha"], "pending", "checks are running")
        paths = changed_paths(pull["base"]["sha"], "HEAD")
        release = pull["base"]["ref"] == "main"
    elif event_name == "push":
        paths = changed_paths(event["before"], "HEAD")
        release = event["ref"] == "refs/heads/main"
    elif event_name == "workflow_dispatch":
        inputs = event.get("inputs") or {}
        paths = [p.strip() for p in (inputs.get("paths") or "").splitlines()]
        release = str(inputs.get("release")).lower() == "true"
        if release:
            paths = []  # as a release whose changes are not only docs
    else:
        raise SystemExit(f"ci_paths: unexpected event {event_name}")

    label_needed = False
    if pull:
        docs_only = classify(paths)["docs_only"]
        label_needed = needs_label(pull["base"]["ref"], pull["head"]["ref"], docs_only)
        if label_needed and LABEL not in [label["name"] for label in pull["labels"]]:
            github.set_gate(pull["head"]["sha"], "pending", f"waits for the label {LABEL}")
            print(f"no label {LABEL}: nothing runs")
            return out

    jobs = wanted(paths, release)
    out["code"], out["all"] = fingerprints()
    if event_name == "workflow_dispatch":
        left = jobs  # started by hand: someone wants to see them run
    else:
        left = remaining(
            jobs,
            passed_jobs(github, f"ci-code-{out['code']}"),
            passed_jobs(github, f"ci-all-{out['all']}"),
        )
    print(f"{len(paths)} changed path(s); needed: {sorted(jobs)}; to run: {sorted(left)}")
    out.update({job: "true" for job in left})
    if pull and left:
        out["gate"] = "true"
    elif pull:
        close_gate(github, pull, label_needed, set(), {})
    return out


def gate(github, event: dict, needs: dict) -> str:
    """After the jobs. `needs` is the workflow's own record: detect's outputs and each result."""
    pull = event["pull_request"]
    asked = needs["detect"]["outputs"]
    required = {job for job in JOBS if asked[job] == "true"}
    results = {job: needs[job]["result"] for job in required}
    docs_only = classify(changed_paths(pull["base"]["sha"], "HEAD"))["docs_only"]
    label_needed = needs_label(pull["base"]["ref"], pull["head"]["ref"], docs_only)
    return close_gate(github, pull, label_needed, required, results)


def write_outputs(values: dict[str, str]) -> None:
    lines = "".join(f"{key}={value}\n" for key, value in values.items())
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(lines)
    sys.stdout.write(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["detect", "gate"])
    step = parser.parse_args(argv).step
    with open(os.environ["GITHUB_EVENT_PATH"]) as fh:
        event = json.load(fh)
    if step == "detect":
        write_outputs(detect(GitHub(), os.environ["GITHUB_EVENT_NAME"], event))
        return 0
    return 1 if gate(GitHub(), event, json.loads(os.environ["NEEDS"])) == "failure" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
