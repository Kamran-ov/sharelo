"""Ticket 089: one test that takes too long fails the run, with its name (scripts/test_times.py)."""

import os
import re
import subprocess
import sys

import pytest

from sharelo.pytest_docs_audit import ROOT

SCRIPT = ROOT / "scripts" / "test_times.py"
PLUGIN = ["-p", "sharelo.pytest_times", "-p", "no:django", "-p", "no:xdist"]


@pytest.fixture
def times(pytester, monkeypatch, tmp_path):
    """Runs a small real suite, then the guard over its report."""
    pytester.makeini("[pytest]\naddopts = -p no:cacheprovider\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(ROOT / "backend"), str(pytester.path)]))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def go(source: str, *args: str) -> tuple[subprocess.CompletedProcess, str]:
        pytester.makepyfile(test_inner=source)
        ran = pytester.runpytest_subprocess(*PLUGIN, "--junitxml=times.xml")
        assert ran.ret == 0
        return guard(*args, "times.xml", cwd=pytester.path), summary.read_text()

    return go


def guard(*args: str, cwd=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True
    )


def test_a_test_that_sleeps_too_long_fails_the_run_with_its_name(times):
    """KEY."""
    done, summary = times(
        """
        import time
        def test_quick(): pass
        def test_sleeps(): time.sleep(0.6)
        """,
        "--limit=0.5",
    )
    assert done.returncode == 1, done.stdout + done.stderr
    told = re.search(r"test_inner\.py::test_sleeps took (0\.\d) s; the limit .* is 0\.5 s", summary)
    assert told and float(told.group(1)) >= 0.6
    assert "docs/testing.md" in summary
    assert "test_quick took" not in summary
    assert "::error" in done.stdout and "test_sleeps" in done.stdout


def test_slow_set_up_counts_and_is_shown_apart(times):
    done, summary = times(
        """
        import time, pytest
        @pytest.fixture
        def slow(): time.sleep(0.6)
        def test_waits(slow): pass
        """,
        "--limit=0.5",
    )
    assert done.returncode == 1
    row = next(line for line in summary.splitlines() if line.startswith("|") and "waits" in line)
    seconds, set_up = (float(cell) for cell in row.strip("| ").split("|")[:2])
    assert seconds >= set_up >= 0.6


def test_a_run_of_fast_tests_passes_and_lists_the_ten_slowest(times):
    """The pair of the KEY."""
    done, summary = times(
        """
        import pytest, time
        @pytest.mark.parametrize("n", range(12))
        def test_n(n): time.sleep(n / 100)
        """
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "12 tests" in summary
    listed = [int(n) for n in re.findall(r"test_n\[(\d+)\]", summary)]
    assert listed == [11, 10, 9, 8, 7, 6, 5, 4, 3, 2]


def test_a_missing_or_empty_report_fails(tmp_path):
    missing = guard(str(tmp_path / "no.xml"))
    assert missing.returncode == 1 and "no.xml" in missing.stdout
    empty = tmp_path / "empty.xml"
    empty.write_text('<testsuites><testsuite name="pytest" tests="0" time="0.1" /></testsuites>')
    nothing = guard(str(empty))
    assert nothing.returncode == 1 and "no test" in nothing.stdout
    # One of two is missing, as after a failed first pass: red, and the other one is still shown.
    good = tmp_path / "good.xml"
    good.write_text('<testsuite><testcase classname="tests.test_a" name="b" time="2"/></testsuite>')
    half = guard(str(good), str(tmp_path / "no.xml"))
    assert half.returncode == 1 and "no.xml" in half.stdout and "tests/test_a.py::b" in half.stdout
    assert guard(str(good)).returncode == 0
    broken = tmp_path / "broken.xml"
    broken.write_text("<testsuites>")
    assert guard(str(broken)).returncode == 1


def test_a_report_of_vitest_is_read_too(tmp_path):
    report = tmp_path / "vitest.xml"
    report.write_text(
        '<testsuites><testsuite name="src/a.test.ts">'
        '<testcase classname="src/a.test.ts" name="slow one" time="31.2"/>'
        '<testcase classname="src/a.test.ts" name="quick" time="0.1"/>'
        "</testsuite></testsuites>"
    )
    done = guard(str(report))
    assert done.returncode == 1
    assert "src/a.test.ts::slow one took 31.2 s; the limit for one test is 30 s" in done.stdout
