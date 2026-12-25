"""Ticket 037: the docs-only CI path is safe only if every test that reads docs is marked
`reads_docs` (sharelo/pytest_docs_audit.py) and the frontend reads none (static scan), with
the path rules in one place (scripts/ci_paths.py)."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from sharelo.pytest_docs_audit import ROOT, load_ci_paths

BACKEND = ROOT / "backend"
PLAN = ROOT / "docs" / "PLAN.md"
ci_paths = load_ci_paths()


@pytest.fixture
def inner_env(pytester, monkeypatch):
    pytester.makeini("[pytest]\naddopts = -p no:cacheprovider\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(BACKEND), str(pytester.path)]))


def _inner(pytester: pytest.Pytester, *extra: str) -> pytest.RunResult:
    """An isolated pytest run with only the audit plugin (no Django, no root conftest)."""
    return pytester.runpytest_subprocess(
        "-p", "sharelo.pytest_docs_audit", "-p", "no:django", "-p", "no:xdist", *extra
    )


def test_unmarked_test_that_opens_a_doc_fails(pytester, inner_env):
    pytester.makepyfile(
        test_inner=f"""
        from pathlib import Path
        def test_reads():
            assert Path({str(PLAN)!r}).read_text()
        """
    )
    result = _inner(pytester)
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*test_inner.py::test_reads opens docs/PLAN.md*reads_docs*"])


def test_marked_test_that_opens_a_doc_passes(pytester, inner_env):
    pytester.makepyfile(
        test_inner=f"""
        from pathlib import Path
        import pytest
        @pytest.mark.reads_docs
        def test_reads():
            assert Path({str(PLAN)!r}).read_text()
        """
    )
    result = _inner(pytester)
    result.assert_outcomes(passed=1)


def test_opening_a_code_file_needs_no_marker(pytester, inner_env):
    code = [str(BACKEND / "pyproject.toml"), str(ROOT / "docs" / "design" / "tokens.css")]
    pytester.makepyfile(
        test_inner=f"""
        from pathlib import Path
        def test_reads():
            for p in {code!r}:
                assert Path(p).read_text()
        """
    )
    result = _inner(pytester)
    result.assert_outcomes(passed=1)


MODULE_READ = """
from pathlib import Path
import pytest
{mark}
TEXT = Path({plan!r}).read_text()
def test_trivial():
    assert TEXT
"""


def test_unmarked_module_that_reads_a_doc_at_import_fails_the_session(pytester, inner_env):
    pytester.makepyfile(test_inner=MODULE_READ.format(mark="", plan=str(PLAN)))
    result = _inner(pytester)
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*test_inner.py opens docs/PLAN.md outside a test*"])


def test_marked_module_that_reads_a_doc_at_import_passes(pytester, inner_env):
    mark = "pytestmark = pytest.mark.reads_docs"
    pytester.makepyfile(test_inner=MODULE_READ.format(mark=mark, plan=str(PLAN)))
    result = _inner(pytester)
    assert result.ret == 0
    result.assert_outcomes(passed=1)


def test_unattributed_open_outside_a_test_fails_the_session(pytester, inner_env):
    # A plugin (no test module, no conftest on the stack) reads a doc during collection.
    pytester.makepyfile(
        docsreader=f"""
        from pathlib import Path
        def pytest_collection_modifyitems(items):
            Path({str(PLAN)!r}).read_text()
        """
    )
    pytester.makepyfile(test_inner="def test_trivial():\n    pass\n")
    result = _inner(pytester, "-p", "docsreader")
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*unattributed open of docs/PLAN.md outside any test*"])


def test_conftest_that_reads_a_doc_fails_the_session(pytester, inner_env):
    pytester.makeconftest(
        f"""
        from pathlib import Path
        def pytest_collection_modifyitems(items):
            Path({str(PLAN)!r}).read_text()
        """
    )
    pytester.makepyfile(test_inner="def test_trivial():\n    pass\n")
    result = _inner(pytester)
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*conftest.py opens docs/PLAN.md*cannot carry the marker*"])


MODULE_FIXTURE = """
from pathlib import Path
import pytest
{mark}
@pytest.fixture(scope="module")
def plan_text():
    return Path({plan!r}).read_text()
def test_uses(plan_text):
    assert plan_text
"""


def test_module_scoped_fixture_reading_a_doc_needs_the_module_marker(pytester, inner_env):
    pytester.makepyfile(test_inner=MODULE_FIXTURE.format(mark="", plan=str(PLAN)))
    result = _inner(pytester)
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*fixture module test_inner opens docs/PLAN.md*"])


def test_module_scoped_fixture_reading_a_doc_passes_with_the_module_marker(pytester, inner_env):
    mark = "pytestmark = pytest.mark.reads_docs"
    pytester.makepyfile(test_inner=MODULE_FIXTURE.format(mark=mark, plan=str(PLAN)))
    result = _inner(pytester)
    assert result.ret == 0
    result.assert_outcomes(passed=1)


# ---- the frontend never reads a docs-only path (the pytest audit cannot see vitest) ----

FRONTEND = ROOT / "frontend"
FRONTEND_SOURCES = [
    FRONTEND / "vite.config.ts",
    FRONTEND / "playwright.config.ts",
    FRONTEND / "package.json",
]
FRONTEND_DIRS = [FRONTEND / "src", FRONTEND / "guard", FRONTEND / "scripts"]
QUOTED = re.compile(r"""["'`]([^"'`\s]*)["'`]""")


def docs_references(text: str) -> list[str]:
    """Quoted strings that point at a docs-only path, in any relative form, or a raw .md
    import."""
    hits = []
    for literal in QUOTED.findall(text):
        path = literal.split("?", 1)[0]
        stripped = re.sub(r"^(\.\./|\./|/)+", "", path)
        if ".md?raw" in literal or (stripped and ci_paths.is_docs_path(stripped)):
            if path.startswith(("../", "./", "/", "docs/", "tickets/")) or path.endswith(".md"):
                hits.append(literal)
    return hits


def test_frontend_never_references_a_docs_only_path():
    files = [*FRONTEND_SOURCES]
    for directory in FRONTEND_DIRS:
        files += [
            p
            for p in directory.rglob("*")
            if p.is_file() and p.suffix in {".ts", ".tsx", ".mjs", ".js"}
        ]
    assert len(files) > 20  # the scan covers the real tree
    found = {str(p.relative_to(ROOT)): docs_references(p.read_text()) for p in files}
    assert {k: v for k, v in found.items() if v} == {}


def test_frontend_docs_scan_flags_a_planted_reference():
    planted = [
        'import x from "../../docs/ops.md?raw";',
        'read("../docs/specs/037.md")',
        'read("../README.md")',
        'const t = "../tickets/x.md";',
    ]
    for line in planted:
        assert len(docs_references(line)) == 1, line
    for line in [
        'read("../docs/design/tokens.css")',
        'const s = "adocs/x";',
        'f("docs/design/a.svg")',
    ]:
        assert docs_references(line) == [], line


# ---- scripts/ci_paths.py: the CI contract ----

PR = ("pull_request", "refs/pull/51/merge")
DEVELOP = ("push", "refs/heads/develop")
MAIN = ("push", "refs/heads/main")


@pytest.mark.parametrize(
    ("paths", "event", "expected"),
    [
        (["docs/specs/037.md"], PR, (True, False, False)),
        (["tickets/037-x.md", "README.md", "CLAUDE.md"], PR, (True, False, False)),
        (["frontend/src/notes.md"], PR, (False, False, False)),
        (["backend/ledger/README.md"], PR, (False, False, False)),
        (["deploy/README.md"], PR, (False, True, False)),
        ([".github/x.md"], PR, (False, False, False)),
        (["docs/design/tokens.css"], PR, (False, False, False)),
        (["docs/specs/037.md", "backend/x.py"], PR, (False, False, False)),
        ([], PR, (False, False, False)),
        (["deploy/backup.sh"], PR, (False, True, False)),
        (["backend/ledger/models.py"], PR, (False, False, False)),
        (["Makefile"], PR, (False, False, True)),
        (["scripts/cron-smoke.sh"], PR, (False, True, True)),
        (["scripts/move-rehearsal.sh"], PR, (False, True, True)),
        (["scripts/move_rehearsal_app.py"], PR, (False, True, True)),
        (["frontend/package-lock.json"], PR, (False, True, True)),
        (["backend/requirements.txt"], PR, (False, True, True)),
        (["backend/Dockerfile", "compose.prod.yml"], PR, (False, True, False)),
        ([".github/workflows/ci.yml"], PR, (False, True, True)),
        (["docs/specs/037.md"], DEVELOP, (False, False, True)),
        (["deploy/backup.sh"], DEVELOP, (False, True, True)),
        (["docs/specs/037.md"], MAIN, (False, True, True)),
        (["docs/specs/037.md"], ("workflow_dispatch", "refs/heads/x"), (True, False, False)),
    ],
)
def test_docs_only_rule_matches_the_ci_contract(paths, event, expected):
    kind, ref = event
    kind = "pull_request" if kind == "workflow_dispatch" else kind
    got = ci_paths.classify(paths, kind, ref)
    assert (got["docs_only"], got["images"], got["selftest"]) == expected


def _detect(tmp_path: Path, *args: str) -> tuple[subprocess.CompletedProcess, str]:
    """The workflow's own invocation of scripts/ci_paths.py, with $GITHUB_OUTPUT."""
    out = tmp_path / "github_output"
    out.write_text("")
    done = subprocess.run(
        [sys.executable, "scripts/ci_paths.py", "--event", "pull_request", "--ref", "r", *args],
        cwd=ROOT,
        env={**os.environ, "GITHUB_OUTPUT": str(out)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done, out.read_text()


def test_ci_paths_writes_all_three_outputs(tmp_path):
    done, written = _detect(tmp_path, "--diff-base", "HEAD", "--diff-head", "HEAD")
    assert done.returncode == 0, done.stderr
    assert re.fullmatch(r"docs_only=false\nimages=false\nselftest=false\n", written)


def test_ci_paths_fails_and_writes_nothing_when_git_diff_fails(tmp_path):
    missing = "0" * 40
    done, written = _detect(tmp_path, "--diff-base", missing, "--diff-head", "HEAD")
    assert done.returncode != 0
    assert "git diff" in done.stderr
    assert written == ""
