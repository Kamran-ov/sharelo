"""Ticket 086: which CI jobs run, when an earlier pass on the same code counts, and when the commit
status `gate` may turn green (scripts/ci_paths.py, ADR 034). Real throwaway git repositories, and
a GitHub that answers from plain data."""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from sharelo.pytest_docs_audit import ROOT, load_ci_paths

ci = load_ci_paths()

REPO_ID = 1
BACKEND = set(ci.BACKEND_JOBS)
CODE = BACKEND | {"frontend"}
FULL = CODE | {"selftest", "server", "move-in"}


class Repo:
    """A repository with app code, docs and a Dockerfile; `base` is its first commit."""

    def __init__(self, path: Path):
        self.path = path
        self._git("init", "-q", "-b", "develop")
        self.write("backend/app.py", "x = 1\n")
        self.write("docs/REVIEW-LOG.md", "log\n")
        self.write("tickets/086.md", "status: in-review\n")
        self.write("Dockerfile", "FROM scratch\n")
        self.base = self.commit()

    def _git(self, *args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
        done = subprocess.run(
            ["git", *who, *args], cwd=self.path, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    def write(self, name: str, text: str) -> None:
        file = self.path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def commit(self) -> str:
        self._git("add", "-A")
        self._git("commit", "-q", "--allow-empty", "-m", "c")
        return self._git("rev-parse", "HEAD")


class FakeGitHub:
    def __init__(self):
        self.runs: list[dict] = []
        self.statuses: list[tuple[str, str]] = []
        self.pull: dict | None = None
        self.broken = ()

    def ran(self, repo_code: str, repo_all: str, jobs: dict, **changes) -> None:
        """An earlier run of the workflow on these fingerprints, with each job's conclusion."""
        run = {"path": ci.WORKFLOW, "fork": False, "expired": False, **changes}
        self.runs.append(
            {**run, "names": (f"ci-code-{repo_code}", f"ci-all-{repo_all}")} | {"jobs": jobs}
        )

    def get(self, path: str):
        if any(part in path for part in self.broken):
            raise OSError("no answer")
        if match := re.fullmatch(r"actions/artifacts\?name=([\w-]+)&per_page=20", path):
            listed = [
                {
                    "expired": run["expired"],
                    "workflow_run": {
                        "id": number,
                        "repository_id": REPO_ID,
                        "head_repository_id": 2 if run["fork"] else REPO_ID,
                    },
                }
                for number, run in enumerate(self.runs)
                if match.group(1) in run["names"]
            ]
            return {"artifacts": listed}
        if match := re.fullmatch(r"actions/runs/(\d+)", path):
            return {"path": self.runs[int(match.group(1))]["path"]}
        if match := re.fullmatch(r"actions/runs/(\d+)/jobs\?per_page=100", path):
            jobs = self.runs[int(match.group(1))]["jobs"]
            return {"jobs": [{"name": name, "conclusion": end} for name, end in jobs.items()]}
        assert path == f"pulls/{self.pull['number']}", path
        return self.pull

    def set_gate(self, sha: str, state: str, description: str) -> None:
        self.statuses.append((sha, state))

    @property
    def state(self) -> str:
        return self.statuses[-1][1]


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Repo:
    monkeypatch.chdir(tmp_path)
    return Repo(tmp_path)


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


def pull_request(repo, github, *, labels=(), base="develop", head="claude/086-x") -> dict:
    """The event for the repository's current commit; GitHub's own copy says the same."""
    pull = {
        "number": 131,
        "state": "open",
        "head": {"sha": repo._git("rev-parse", "HEAD"), "ref": head},
        "base": {"sha": repo.base, "ref": base},
        "labels": [{"name": name} for name in labels],
    }
    github.pull = json.loads(json.dumps(pull))
    return {"pull_request": pull}


def jobs_of(out: dict) -> set[str]:
    return {job for job in ci.JOBS if out[job] == "true"}


def finish(github, event, out, **results) -> str:
    """The `decide` job after `detect`: every job it asked for ends in success unless told."""
    needs = {"detect": {"result": "success", "outputs": out}}
    for job in ci.JOBS:
        default = "success" if out[job] == "true" else "skipped"
        needs[job] = {"result": results.get(job.replace("-", "_"), default), "outputs": {}}
    return ci.gate(github, event, needs)


def run(github, event, **results) -> tuple[set[str], str]:
    out = ci.detect(github, "pull_request", event)
    if out["gate"] == "true":
        assert finish(github, event, out, **results) == github.state
    return jobs_of(out), github.state


# ---- KEY 2: a ticket is green only with the label and with every check passed ----


@pytest.mark.parametrize("labels", [(), ("plan-review",)])
@pytest.mark.parametrize("changed", ["backend/app.py", "docs/specs/086.md"])
def test_a_ticket_without_the_label_never_gets_a_green_gate(repo, github, labels, changed):
    repo.write(changed, "changed\n")
    repo.commit()
    code, everything = ci.fingerprints()
    # Not even when the same files passed before.
    github.ran(code, everything, dict.fromkeys(ci.JOBS, "success"))
    jobs, state = run(github, pull_request(repo, github, labels=labels))
    assert (jobs, state) == (set(), "pending")


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
@pytest.mark.parametrize("job", sorted(CODE))
def test_a_ticket_with_the_label_and_a_job_that_did_not_pass_is_not_green(
    repo, github, job, result
):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event, **{job.replace("-", "_"): result}) == (CODE, "failure")


def test_a_ticket_with_the_label_and_every_check_passed_is_green(repo, github):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == (CODE, "success")
    assert [state for _, state in github.statuses] == ["pending", "success"]
    assert {sha for sha, _ in github.statuses} == {event["pull_request"]["head"]["sha"]}


# ---- KEY 3: a broken image stops a release ----


@pytest.mark.parametrize("job", ["server", "move-in", "selftest"])
def test_a_release_with_a_broken_image_is_stopped(repo, github, job):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    code, everything = ci.fingerprints()
    # The ticket's own run never built an image: nothing it depends on was in the ticket.
    passed = dict.fromkeys(CODE, "success") | {"server": "skipped"}
    github.ran(code, everything, passed)
    event = pull_request(repo, github, base="main", head="develop")
    result = run(github, event, **{job.replace("-", "_"): "failure"})
    assert result == (FULL - CODE, "failure")


def test_a_release_whose_images_already_passed_on_this_code_is_green_at_once(repo, github):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    github.ran(*ci.fingerprints(), dict.fromkeys(FULL, "success"))
    event = pull_request(repo, github, base="main", head="develop")
    assert run(github, event) == (set(), "success")


# ---- KEY 4: only a real success on the same code counts ----


@pytest.mark.parametrize(
    "changes",
    [
        {"fork": True},
        {"path": ".github/workflows/other.yml"},
        {"expired": True},
        {"jobs": dict.fromkeys(ci.BACKEND_JOBS, "skipped") | {"frontend": "cancelled"}},
        {"jobs": dict.fromkeys(ci.BACKEND_JOBS, "failure") | {"frontend": None}},
        {"broken": ("actions/artifacts",)},
        {"broken": ("/jobs",)},
        {"code": "0" * 64},
    ],
    ids=str,
)
def test_only_a_real_success_on_the_same_code_is_reused(repo, github, changes):
    changes = dict(changes)
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    code, everything = ci.fingerprints()
    if "code" in changes:
        code = everything = changes.pop("code")
    github.broken = changes.pop("broken", ())
    jobs = changes.pop("jobs", dict.fromkeys(CODE, "success"))
    github.ran(code, everything, jobs, **changes)
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event, backend_1="failure") == (CODE, "failure")


def test_a_success_on_the_same_code_is_reused_and_named_job_by_job(repo, github):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    github.ran(
        *ci.fingerprints(), dict.fromkeys(ci.BACKEND_JOBS, "success") | {"frontend": "failure"}
    )
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == ({"frontend"}, "success")


def test_move_in_never_runs_without_the_job_that_packs_for_it(repo, github):
    repo.write("Dockerfile", "FROM scratch\nLABEL a=b\n")
    repo.commit()
    passed = {"server": "success", "move-in": "failure"}
    github.ran(*ci.fingerprints(), passed)
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == (CODE | {"server", "move-in"}, "success")


# ---- KEY 5: the label or the head changed while the jobs ran ----


def _label_gone(github):
    github.pull["labels"] = []


def _new_head(github):
    github.pull["head"]["sha"] = "f" * 40


def _closed(github):
    github.pull["state"] = "closed"


def _no_answer(github):
    github.broken = ("pulls/",)


@pytest.mark.parametrize("meanwhile", [_label_gone, _new_head, _closed, _no_answer])
@pytest.mark.parametrize("reused", [False, True], ids=["after the jobs", "nothing left to run"])
def test_success_is_not_written_when_the_label_or_the_head_changed_meanwhile(
    repo, github, meanwhile, reused
):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    if reused:
        github.ran(*ci.fingerprints(), dict.fromkeys(CODE, "success"))
    event = pull_request(repo, github, labels=["result-review"])
    meanwhile(github)
    jobs, state = run(github, event)
    assert (jobs, state) == (set() if reused else CODE, "pending")
    assert "success" not in [state for _, state in github.statuses]


def test_success_is_written_when_nothing_changed_meanwhile(repo, github):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    github.ran(*ci.fingerprints(), dict.fromkeys(CODE, "success"))
    event = pull_request(repo, github, labels=["result-review", "other"])
    assert run(github, event) == (set(), "success")


# ---- the events of a ticket, one by one ----


def _reviewed_ticket(repo, github) -> None:
    """A ticket with backend code whose full checks passed."""
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    github.ran(*ci.fingerprints(), dict.fromkeys(CODE, "success"))


def test_a_review_log_push_after_accept_runs_only_docs_and_gate_turns_green(repo, github):
    _reviewed_ticket(repo, github)
    repo.write("docs/REVIEW-LOG.md", "log\n- Ticket 086\n")
    repo.write("tickets/086.md", "status: done\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == ({"docs"}, "success")
    assert run(github, event, docs="failure") == ({"docs"}, "failure")


def test_a_review_log_push_that_also_touches_the_backend_runs_it(repo, github):
    _reviewed_ticket(repo, github)
    repo.write("docs/REVIEW-LOG.md", "log\n- Ticket 086\n")
    repo.write("backend/app.py", "x = 3\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == (CODE, "success")


def _push(repo, github, before: str, ref: str = "refs/heads/develop") -> set[str]:
    out = ci.detect(github, "push", {"before": before, "ref": ref})
    assert out["gate"] == "false"
    assert github.statuses == []  # a push has no pull request to block
    return jobs_of(out)


def test_after_a_squash_merge_only_docs_or_nothing_runs(repo, github):
    _reviewed_ticket(repo, github)
    assert _push(repo, github, repo.base) == set()
    # `develop` had other docs than the pull request was tested with.
    repo.write("tickets/087.md", "status: ready\n")
    repo.commit()
    assert _push(repo, github, repo.base) == {"docs"}
    assert _push(repo, github, repo.base, "refs/heads/main") == {"docs"} | (FULL - CODE)


def test_on_main_server_and_move_in_run(repo, github):
    """089: they build and start our images on both architectures, whatever the release changes."""
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    both = {"server", "move-in"}
    assert both <= _push(repo, github, repo.base, "refs/heads/main")
    release = pull_request(repo, github, base="main", head="develop")
    assert both <= run(github, release)[0]
    github.statuses.clear()
    # The pair: the same change on its way into develop builds no image.
    assert not both & _push(repo, github, repo.base)
    ticket = pull_request(repo, github, labels=["result-review"])
    assert not both & run(github, ticket)[0]


@pytest.mark.parametrize("part", sorted(BACKEND))
def test_only_the_part_that_failed_runs_again(repo, github, part):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    github.ran(*ci.fingerprints(), dict.fromkeys(CODE, "success") | {part: "failure"})
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == ({part}, "success")
    assert run(github, event, **{part.replace("-", "_"): "failure"}) == ({part}, "failure")
    # With other docs, the tests that read docs may be in the part that passed.
    repo.write("docs/REVIEW-LOG.md", "log 2\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    assert run(github, event) == ({part, "docs"}, "success")


def test_after_a_squash_merge_onto_other_code_everything_runs(repo, github):
    _reviewed_ticket(repo, github)
    repo.write("backend/other.py", "y = 1\n")
    repo.commit()
    assert _push(repo, github, repo.base) == CODE
    assert _push(repo, github, repo.base, "refs/heads/main") == FULL


def test_only_docs_changed_runs_only_docs_on_every_branch(repo, github):
    repo.write("docs/ops.md", "text\n")
    repo.commit()
    assert _push(repo, github, repo.base) == {"docs"}
    assert _push(repo, github, repo.base, "refs/heads/main") == {"docs"}
    release = pull_request(repo, github, base="main", head="develop")
    assert run(github, release) == ({"docs"}, "success")
    # Kamran's ticket files: no label needed, as before 086.
    tickets = pull_request(repo, github, head="tickets/088")
    assert run(github, tickets) == ({"docs"}, "success")


def test_code_from_any_branch_needs_the_label(repo, github):
    repo.write("backend/app.py", "x = 2\n")
    repo.commit()
    event = pull_request(repo, github, head="tickets/088")
    assert run(github, event) == (set(), "pending")


def test_files_an_image_is_built_from_bring_the_image_jobs(repo, github):
    repo.write("Dockerfile", "FROM broken\n")
    repo.commit()
    event = pull_request(repo, github, labels=["result-review"])
    result = run(github, event, server="failure", move_in="skipped")
    assert result == (CODE | {"server", "move-in"}, "failure")


def test_a_run_by_hand_takes_paths_or_a_release_and_never_sets_the_gate(repo, github):
    def by_hand(**inputs):
        return jobs_of(ci.detect(github, "workflow_dispatch", {"inputs": inputs}))

    # By hand means "run it": an earlier pass does not count.
    github.ran(*ci.fingerprints(), dict.fromkeys(ci.JOBS, "success"))
    assert by_hand(paths="docs/specs/037.md", release="false") == {"docs"}
    assert by_hand(paths="Dockerfile\nMakefile") == FULL
    assert by_hand(paths="docs/specs/037.md", release="true") == FULL
    assert github.statuses == []


def test_a_failing_git_diff_stops_detect_and_leaves_the_gate_pending(repo, github):
    event = pull_request(repo, github, labels=["result-review"])
    event["pull_request"]["base"]["sha"] = "0" * 40
    with pytest.raises(SystemExit, match="git diff"):
        ci.detect(github, "pull_request", event)
    assert github.state == "pending"


# ---- the fingerprint ----


def test_one_changed_byte_or_mode_changes_the_code_fingerprint(repo):
    seen = {ci.fingerprints()[0]}

    def changed() -> bool:
        repo.commit()
        code = ci.fingerprints()[0]
        new = code not in seen
        seen.add(code)
        return new

    repo.write("backend/app.py", "x = 2\n")
    assert changed()
    (repo.path / "backend/app.py").chmod(0o755)
    assert changed()
    (repo.path / "backend/app.py").rename(repo.path / "backend/app2.py")
    assert changed()
    repo.write("docs/design/tokens.css", "a {}\n")  # the frontend reads it
    assert changed()
    assert not changed()  # a commit without a change


def test_a_docs_change_alters_only_the_whole_fingerprint(repo):
    code, everything = ci.fingerprints()
    repo.write("docs/REVIEW-LOG.md", "log 2\n")
    repo.commit()
    assert ci.fingerprints()[0] == code
    assert ci.fingerprints()[1] != everything


# ---- the workflow carries out these rules ----

WORKFLOW = ROOT / ci.WORKFLOW


def test_the_workflow_matches_the_rules():
    flow = yaml.safe_load(WORKFLOW.read_text())
    jobs = flow["jobs"]
    assert set(jobs) == {"detect", "decide", *ci.JOBS}
    # A skipped job counts as passed: none may carry the name of the status.
    assert ci.GATE not in jobs
    outputs = jobs["detect"]["outputs"]
    for job in ci.JOBS:
        # The gate finds a job by its id, a later run by its name: they must be the same.
        assert "name" not in jobs[job]
        assert outputs[job] == f"${{{{ steps.rules.outputs.{job} }}}}"
        assert jobs[job]["if"] == f"needs.detect.outputs.{job} == 'true'"
        assert "detect" in jobs[job]["needs"]
        assert "continue-on-error" not in json.dumps(jobs[job])
    assert set(jobs["decide"]["needs"]) == {"detect", *ci.JOBS}
    # `always()` would let a cancelled run write; without a function a failed job skips the gate.
    assert jobs["decide"]["if"] == "${{ !cancelled() && needs.detect.outputs.gate == 'true' }}"
    assert jobs["decide"]["steps"][-1]["run"] == "python3 scripts/ci_paths.py gate"
    triggers = flow[True]["pull_request"]["types"]  # YAML reads the key `on` as true
    assert {"opened", "synchronize", "reopened", "labeled", "unlabeled", "edited"} == set(triggers)
    assert flow["permissions"] == {
        "contents": "read",
        "actions": "read",
        "pull-requests": "read",
        "statuses": "write",
    }


def test_an_event_that_changes_nothing_cancels_nothing():
    """The condition that skips `detect` is the one that gives the run its own group; if they
    differed, a skipped run could cancel a running check and leave the gate pending."""
    flow = yaml.safe_load(WORKFLOW.read_text())
    group = flow["concurrency"]["group"].removeprefix("ci-${{ ").removesuffix(" }}")
    condition, rest = group.split(" && github.run_id || ")
    assert rest == "github.head_ref || github.ref"
    assert flow["jobs"]["detect"]["if"] == f"!{condition}"
    assert f"github.event.label.name != '{ci.LABEL}'" in condition
