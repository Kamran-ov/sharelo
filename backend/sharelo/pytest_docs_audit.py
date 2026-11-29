"""Ticket 037: every test that opens a docs-only path must be marked `reads_docs`.

CI skips the full suite on a docs-only pull request and runs only `pytest -m reads_docs`
(scripts/ci_paths.py decides). A test that reads docs/ops.md without the marker would then be
skipped exactly when its file changed. This plugin watches `open` audit events in the pytest
process and attributes each docs open to a window:

- inside a test (its setup, call, teardown): that test must carry the marker;
- inside the setup of a module/package/session fixture: the fixture's defining module must
  carry `pytestmark = pytest.mark.reads_docs` (a conftest.py cannot, so it always fails);
- outside any test (module import during collection, conftest import, after the last test):
  the opening module is found on the stack (first `test_*.py` / `conftest.py` frame); it must
  carry the module marker. No such frame = "unattributed", which always fails.

In-test and fixture violations fail the test at teardown; outside-test violations fail the
next test that is set up on that process, and leftovers fail the session at its end. Opens in
a subprocess a test starts are not seen (docs/testing.md).
"""

import os
import sys
import types
from pathlib import Path

import pytest

MARKER = "reads_docs"
ROOT = Path(__file__).resolve().parents[2]
_ROOT = str(ROOT) + os.sep


def load_ci_paths() -> types.ModuleType:
    """scripts/ci_paths.py as a module, without writing scripts/__pycache__ (test_prod_settings
    reads every file under scripts/)."""
    path = ROOT / "scripts" / "ci_paths.py"
    module = types.ModuleType("sharelo_ci_paths")
    module.__file__ = str(path)
    exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
    return module


is_docs_path = load_ci_paths().is_docs_path


class _State:
    def __init__(self) -> None:
        self.item: pytest.Item | None = None
        self.fixtures: list = []  # non-function fixture defs being set up, innermost last
        self.in_test: list[str] = []  # docs paths opened inside the current item's window
        self.by_fixture: list[tuple[str, str]] = []  # (defining module name, path)
        self.outside: list[tuple[str, str]] = []  # (module file or "<unattributed>", path)
        self.installed = False


STATE = _State()


def _module_file(frame) -> str | None:
    while frame is not None:
        name = os.path.basename(frame.f_code.co_filename)
        if name == "conftest.py" or (name.startswith("test_") and name.endswith(".py")):
            return frame.f_code.co_filename
        frame = frame.f_back
    return None


def _audit(event: str, args: tuple) -> None:
    if event != "open":
        return
    target = args[0]
    if isinstance(target, int):
        return
    if isinstance(target, bytes):
        target = os.fsdecode(target)
    path = os.path.normpath(os.path.abspath(os.fspath(target)))
    if not path.startswith(_ROOT):
        return
    rel = path[len(_ROOT) :].replace(os.sep, "/")
    if not is_docs_path(rel):
        return
    if STATE.fixtures:
        STATE.by_fixture.append((STATE.fixtures[-1].func.__module__, rel))
    elif STATE.item is not None:
        STATE.in_test.append(rel)
    else:
        STATE.outside.append((_module_file(sys._getframe(1)) or "<unattributed>", rel))


def _marks(obj) -> list:
    marks = getattr(obj, "pytestmark", [])
    return marks if isinstance(marks, list) else [marks]


def _module_marked(module) -> bool:
    if module is None or os.path.basename(getattr(module, "__file__", "") or "") == "conftest.py":
        return False
    return any(getattr(m, "name", None) == MARKER for m in _marks(module))


def _module_by_file(path: str):
    for module in list(sys.modules.values()):
        if getattr(module, "__file__", None) == path:
            return module
    return None


def _outside_message(module: str, path: str) -> str:
    fix = f"`pytestmark = pytest.mark.{MARKER}`"
    if module == "<unattributed>":
        return (
            f"an unattributed open of {path} outside any test (no test module or conftest on "
            f"the stack); move the read into a test module marked {fix}"
        )
    if module.endswith("conftest.py"):
        return (
            f"{module} opens {path} outside a test; a conftest.py cannot carry the marker: move "
            f"the read into a test module marked {fix}"
        )
    return f"{module} opens {path} outside a test but is not marked {fix}"


def _outside_violations() -> list[str]:
    found = {
        _outside_message(module, path)
        for module, path in STATE.outside
        if module == "<unattributed>" or not _module_marked(_module_by_file(module))
    }
    STATE.outside.clear()
    return sorted(found)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{MARKER}: opens a file a docs-only change can touch (docs/** except docs/design, "
        "tickets/**, root *.md); runs in the CI docs job (ticket 037)",
    )
    if not STATE.installed:
        # An audit hook cannot be removed; one per process, inspecting only `open` events.
        sys.addaudithook(_audit)
        STATE.installed = True


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.scope == "function":
        return (yield)
    STATE.fixtures.append(fixturedef)
    try:
        return (yield)
    finally:
        STATE.fixtures.pop()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item):
    STATE.item = item
    STATE.in_test.clear()
    STATE.by_fixture.clear()
    outside = _outside_violations()
    if outside:
        pytest.fail("docs audit (ticket 037):\n" + "\n".join(outside), pytrace=False)
    return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem):
    try:
        return (yield)
    finally:
        problems = []
        if STATE.in_test and item.get_closest_marker(MARKER) is None:
            problems += [
                f"{item.nodeid} opens {path} but is not marked @pytest.mark.{MARKER}"
                for path in sorted(set(STATE.in_test))
            ]
        problems += [
            f"fixture module {module} opens {path} in a module/session fixture but is not "
            f"marked `pytestmark = pytest.mark.{MARKER}`"
            for module, path in sorted(set(STATE.by_fixture))
            if not _module_marked(sys.modules.get(module))
        ]
        STATE.item = None
        STATE.in_test.clear()
        STATE.by_fixture.clear()
        if problems:
            pytest.fail("docs audit (ticket 037):\n" + "\n".join(problems), pytrace=False)


def pytest_sessionfinish(session: pytest.Session, exitstatus) -> None:
    late = _outside_violations()
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:
        workeroutput["docs_audit"] = late
        return
    late += getattr(session.config, "_docs_audit_from_workers", [])
    if late:
        session.config._docs_audit_late = late
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error) -> None:
    found = getattr(node, "workeroutput", {}).get("docs_audit") or []
    node.config._docs_audit_from_workers = [
        *getattr(node.config, "_docs_audit_from_workers", []),
        *found,
    ]


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    late = getattr(config, "_docs_audit_late", [])
    if late:
        terminalreporter.section("docs audit (ticket 037)", red=True)
        for line in late:
            terminalreporter.write_line(line)
