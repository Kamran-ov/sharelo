"""Ticket 086: scripts/bash_guard.py, the PreToolUse hook that says what to do instead when a shell
command would stop a session. Run as Claude Code runs it: JSON on stdin, exit code, stderr."""

import json
import os
import re
import subprocess
import sys

import pytest

from sharelo.pytest_docs_audit import ROOT

GUARD = ROOT / "scripts" / "bash_guard.py"
SETTINGS = ROOT / ".claude" / "settings.json"

WRITE = "Use the Write or Edit tool. This is not a refusal, carry on."
FOREGROUND = "Run it in the foreground, one command."
ONE_BY_ONE = (
    "Run each command on its own, without a loop or a wait. This is not a refusal, carry on."
)
SERVER = "This never ends: use make test or make e2e, which start and stop the servers."
LOG_ONCE = "Read the log once, without -f."
NO_FORCE = "Never force-push: fetch, bring the remote commits in, and push again."
NOT_PROTECTED = "Not from a session: push the ticket branch, the PR brings it to develop."
NO_MERGE = "Not from a session: the Author merges through the PR."
NO_SUDO = "Run it without sudo."
NO_WIPE = "Remove only the folder you mean, by its full path."


def run_raw(stdin: str, guard=GUARD, cwd=ROOT) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}
    env.pop("TMPDIR", None)
    return subprocess.run(
        [sys.executable, str(guard)],
        input=stdin,
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
    )


def guard(command: str, cwd=ROOT) -> subprocess.CompletedProcess:
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    return run_raw(json.dumps(call))


def assert_rejected(command: str, sentence: str) -> None:
    done = guard(command)
    assert (done.returncode, done.stderr.strip()) == (2, sentence), command
    assert done.stdout == "", command


def assert_passes(command: str) -> None:
    done = guard(command)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", ""), command


# ---- KEY 1: the commands that stopped 072, 074 and 075 (issues #113, #123, #126, #128) ----

STOPPED = {
    "072 plan written, committed and pushed in one command": (
        "cat > docs/specs/072.md <<'EOF'\n"
        "# 072 — Export what I see\n\nIt's one file; a `>` in here is text.\n"
        "EOF\n"
        'git add -A && git commit -m "072: plan" && git push -u origin claude/072-export-expenses',
        WRITE,
    ),
    "074 tsc, tests and build at once": (
        "cd /tmp/trial/frontend && npm install --silent && "
        "(npx tsc --noEmit > /tmp/tsc.txt 2>&1 &\n npm test > /tmp/test.txt 2>&1 &\n"
        " npm run build > /tmp/build.txt 2>&1 &\n wait)",
        FOREGROUND,
    ),
    "075 a script that changes 15 files, then migration and tests": (
        "cd backend && python3 - <<'PY'\n"
        "from pathlib import Path\n"
        "p = Path('accounts/services/auth.py')\n"
        "p.write_text(p.read_text().replace('a', 'b'))\n"
        "PY\n"
        "python3 manage.py makemigrations accounts && python3 -m pytest tests/test_sign_up.py",
        WRITE,
    ),
    "075 one vitest file eight times": (
        "cd frontend && sh -c 'for i in 1 2 3 4 5 6 7 8; do npx vitest run "
        "src/desktop/screens/DesktopRemaining.test.tsx; done'",
        FOREGROUND,
    ),
}


@pytest.mark.parametrize("name", STOPPED)
def test_the_commands_that_stopped_a_ticket_get_the_sentence(name):
    assert_rejected(*STOPPED[name])


NORMAL = [
    "make test",
    "make test > /tmp/x 2>&1",
    "make test-backend PYTEST_ARGS='tests/test_bash_guard.py -v' 2>&1 | tail -40",
    "git push",
    "git push -u origin claude/086-builder-guard-and-cheaper-ci",
    "git fetch origin develop && git checkout -b claude/086-x origin/develop",
    "gh pr create --base develop --title '086: x' --body \"$(cat <<'EOF'\n"
    "a > b & c; while it's true: tail -f (see `x`)\nEOF\n)\"",
    "gh pr create --base develop --title x --body-file - <<'EOF'\n"
    "cat > docs/x.md & while true; do sleep 1; done\nEOF",
    "git commit -F - <<'EOF'\n086: what changed\n\nIt's > 3 & done\nEOF",
    'psql "$DATABASE_URL" <<EOF\nselect 1 where 2 > 1;\nEOF',
    "timeout 1800 gh run watch 52518929792 --exit-status",
    "cd backend && python3 manage.py makemigrations ledger",
    'gh api repos/o/r/issues/1/comments -f body="… > x & y | z"',
    "python3 -c 'import json,sys; print(json.load(sys.stdin)[\"x\"])'",
    "echo problem >&2",
    "echo problem 1>&2",
    "gh api -X DELETE repos/o/r/issues/1/labels/plan-review > /dev/null",
    "sed -n '1,40p' docs/testing.md | grep -c '>' || true",
    "PATH=/tmp/venv/bin:$PATH make test PYTHON=/tmp/venv/bin/python",
    "git diff --stat && git status --short; git log -3 --format='%h %s <%an>'",
    "CHROMIUM_PATH=/opt/pw-browsers/chromium make e2e",
    "grep -rn 'a && b' backend/tests/*.py | head -5",
]


@pytest.mark.parametrize("command", NORMAL)
def test_normal_commands_of_the_routine_pass(command):
    assert_passes(command)


# ---- each row of the table in docs/specs/086.md, section 1: rejected and allowed ----


@pytest.mark.parametrize(
    "command",
    [
        "echo x > docs/x.md",
        "echo x >> tickets/086.md",
        "echo x >| README.md",
        "make lint &> lint.txt",
        "make lint >& lint.txt",
        "echo x | tee docs/x.md",
        "echo x | tee -a /tmp/a docs/x.md",
        f"echo x > {ROOT}/x",
        "cd /tmp && echo x > " + str(ROOT) + "/x",
        "cd backend && echo x > ../x",
        "F=docs/x.md; echo x > $F",
        'echo x > "$NOBODY_KNOWS/x"',
        "git status; { echo a; echo b; } > notes.txt",
        "if true; then echo x > notes.txt; fi",
        "bash <<'EOF'\necho x > notes.txt\nEOF",
        "python3 -c \"open('x.py', 'w').write('a')\"",
        "python3 -c \"from pathlib import Path; Path('x').write_bytes(b'')\"",
        "/tmp/venv/bin/python - <<EOF\nwith open(name, mode='a') as fh:\n    fh.write('x')\nEOF",
        "python3 <<EOF\nimport shutil; shutil.copy('a', 'b')\nEOF",
        "node -e \"require('fs').writeFileSync('x.ts', 'a')\"",
        "node --input-type=module - <<'EOF'\nimport fs from 'fs'; fs.appendFileSync(p, 'a')\nEOF",
    ],
)
def test_writing_repository_files_from_the_shell_is_rejected(command):
    assert_rejected(command, WRITE)


@pytest.mark.parametrize(
    "command",
    [
        "echo x > /tmp/x",
        "cd /tmp && echo x > x",
        "S=/tmp/scratch; echo x > $S/x",
        'F=$(mktemp); gh api user > "$F"',
        "echo x | tee /tmp/x",
        "cat <<EOF | grep x\na > b\nEOF",
        "grep x <<< 'a > b'",
        "sort < README.md",
        "[[ 3 > 2 ]] && echo yes",
        "echo $((3 > 2))",
        "echo a \\> b",
        "python3 -c \"open('/tmp/x', 'w').write('a')\"",
        "python3 -c \"print(open('README.md', 'r').read(), len('w'))\"",
        "python3 scripts/ci_paths.py --help",
        "node -e \"console.log(require('fs').readFileSync('package.json', 'utf8'))\"",
        "make schema",
        "cp /tmp/list.txt docs/specs/086-test-listing.txt",
    ],
)
def test_writing_elsewhere_and_reading_pass(command):
    assert_passes(command)


@pytest.mark.parametrize(
    ("command", "sentence"),
    [
        ("make test &", FOREGROUND),
        ("make test & make e2e", FOREGROUND),
        ("(make lint; make test) &", FOREGROUND),
        ("timeout 60 tail -n 5 -f /tmp/x", FOREGROUND),
        ("tail --follow=name /tmp/x", FOREGROUND),
        ("env A=1 watch ls", FOREGROUND),
        ("bash -lc 'make test'", FOREGROUND),
        ("echo $(sh -c 'echo x')", FOREGROUND),
        ("git status; for f in a b; do echo $f; done", ONE_BY_ONE),
        ("for ((;;)); do make test; done", ONE_BY_ONE),
        ("ls | while read f; do echo $f; done", ONE_BY_ONE),
        ("make lint && sleep 5 && make test", ONE_BY_ONE),
        ("cd backend && python3 manage.py runserver 8000", SERVER),
        ("cd frontend && npx vite --port 4100", SERVER),
        ("npm --prefix frontend run dev", SERVER),
        ("docker compose -f compose.prod.yml up db", SERVER),
        ("docker compose -f compose.prod.yml logs --follow db", LOG_ONCE),
        ("git push -u origin claude/086-x --force", NO_FORCE),
        ("git push origin +claude/086-x", NO_FORCE),
        ("git push origin HEAD:develop", NOT_PROTECTED),
        ("git push origin HEAD:refs/heads/main", NOT_PROTECTED),
        ("git fetch origin develop && git merge origin/develop", NO_MERGE),
        ("make lint && sudo make test", NO_SUDO),
        ("rm -r -f /home", NO_WIPE),
    ],
)
def test_what_never_ends_or_is_not_for_a_session_is_rejected(command, sentence):
    assert_rejected(command, sentence)


@pytest.mark.parametrize(
    "command",
    [
        "make lint && make test",
        "tail -n 5 /tmp/x",
        "tail -40 /tmp/x",
        "bash scripts/cloud-setup.sh",
        "echo 'for x in y; sleep 5'",
        "git commit -m 'watch the while loop & sleep'",
        "cd frontend && npx vite build",
        "cd frontend && npx vitest run src/lib/money.test.ts",
        "npm --prefix frontend run build",
        "docker compose -f compose.prod.yml up -d db",
        "docker compose -f compose.prod.yml logs --tail 20 db",
        "git push origin claude/086-main",
        "git merge-base HEAD origin/develop",
        "git log --merges -3",
        "rm -rf /tmp/trial/node_modules",
        "gh api repos/o/r/pulls/1/merge -X PUT",
    ],
)
def test_the_legitimate_neighbour_of_each_row_passes(command):
    assert_passes(command)


# ---- the settings: every deny rule has a sentence, and the guard only ever rejects ----

DENY_EXAMPLES = {
    "Bash(while:*)": ("while true; do make test; done", ONE_BY_ONE),
    "Bash(until:*)": ("until make test; do echo again; done", ONE_BY_ONE),
    "Bash(for:*)": ("for i in 1 2 3; do make test; done", ONE_BY_ONE),
    "Bash(watch:*)": ("watch gh run list", FOREGROUND),
    "Bash(tail -f:*)": ("tail -f /tmp/x", FOREGROUND),
    "Bash(tail -F:*)": ("tail -F /tmp/x", FOREGROUND),
    "Bash(sleep:*)": ("sleep 60", ONE_BY_ONE),
    "Bash(nohup:*)": ("nohup make test", FOREGROUND),
    "Bash(setsid:*)": ("setsid make test", FOREGROUND),
    "Bash(bash -c:*)": ("bash -c 'make test'", FOREGROUND),
    "Bash(sh -c:*)": ("sh -c 'make test'", FOREGROUND),
    "Bash(python manage.py runserver:*)": ("python manage.py runserver", SERVER),
    "Bash(npm run dev:*)": ("npm run dev", SERVER),
    "Bash(npx vite:*)": ("npx vite", SERVER),
    "Bash(docker compose up)": ("docker compose up", SERVER),
    "Bash(docker compose logs -f:*)": ("docker compose logs -f backend", LOG_ONCE),
    "Bash(docker logs -f:*)": ("docker logs -f backend", LOG_ONCE),
    "Bash(git push --force:*)": ("git push --force origin claude/086-x", NO_FORCE),
    "Bash(git push -f:*)": ("git push -f origin claude/086-x", NO_FORCE),
    "Bash(git push origin main:*)": ("git push origin main", NOT_PROTECTED),
    "Bash(git push origin develop:*)": ("git push origin develop", NOT_PROTECTED),
    "Bash(git merge:*)": ("git merge origin/develop", NO_MERGE),
    "Bash(rm -rf /:*)": ("rm -rf /", NO_WIPE),
    "Bash(sudo:*)": ("sudo make install", NO_SUDO),
}


def rules_without_a_sentence(rules: list[str]) -> list[str]:
    """Rules with no example here, or whose example is not a command the rule matches."""
    missing = []
    for rule in rules:
        prefix = re.sub(r"(:\*)?\)$", "", rule.removeprefix("Bash("))
        example = DENY_EXAMPLES.get(rule, ("", ""))[0]
        if not example.startswith(prefix):
            missing.append(rule)
    return missing


def test_every_deny_rule_has_a_sentence():
    rules = json.loads(SETTINGS.read_text())["permissions"]["deny"]
    assert rules_without_a_sentence(rules) == []
    assert rules_without_a_sentence([*rules, "Bash(shutdown:*)"]) == ["Bash(shutdown:*)"]
    for rule in rules:
        assert_rejected(*DENY_EXAMPLES[rule])


def test_settings_register_the_guard_and_keep_every_deny_rule():
    settings = json.loads(SETTINGS.read_text())
    # The rules of before 086: the guard adds sentences, it replaces no rule.
    assert set(DENY_EXAMPLES) <= set(settings["permissions"]["deny"])
    (entry,) = settings["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Bash"
    assert entry["hooks"] == [
        {"type": "command", "command": 'python3 "$CLAUDE_PROJECT_DIR/scripts/bash_guard.py"'}
    ]


def test_the_registered_command_works_from_any_folder(tmp_path):
    (entry,) = json.loads(SETTINGS.read_text())["hooks"]["PreToolUse"]
    call = {"tool_input": {"command": f"echo x > {ROOT}/x"}, "cwd": str(tmp_path)}
    done = subprocess.run(
        entry["hooks"][0]["command"],
        shell=True,
        input=json.dumps(call),
        cwd=tmp_path,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert (done.returncode, done.stderr.strip()) == (2, WRITE)


def test_the_guard_never_approves():
    # An "allow" from a hook would skip the permission check: nothing may be printed on stdout.
    for command in ["make test", "git push", "ls"]:
        done = guard(command)
        assert (done.returncode, done.stdout) == (0, "")
    assert "permissionDecision" not in GUARD.read_text()


@pytest.mark.parametrize(
    "stdin",
    ["not json", "[]", "{}", '{"tool_input": {"command": 5}}'],
)
def test_a_broken_guard_lets_the_call_through(stdin):
    done = run_raw(stdin)
    assert done.returncode == 1
    assert done.stdout == ""


def test_an_exception_inside_the_guard_lets_the_call_through(tmp_path):
    broken = tmp_path / "bash_guard.py"
    source = GUARD.read_text()
    assert source.count("def judge(") == 1
    broken.write_text(
        source.replace("def judge(", "def judge(*_):\n    raise ValueError\n\n\ndef _(", 1)
    )
    call = json.dumps({"tool_input": {"command": "echo x > README.md"}, "cwd": str(ROOT)})
    assert run_raw(call).returncode == 2
    done = run_raw(call, guard=broken)
    assert (done.returncode, done.stdout) == (1, "")


def test_a_command_the_guard_cannot_read_passes_to_the_normal_check():
    done = guard("echo 'never closed")
    assert (done.returncode, done.stdout) == (1, "")
