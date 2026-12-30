"""Ticket 089: CI runs the backend tests in parts; together they are the whole suite."""

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from sharelo.pytest_docs_audit import ROOT

BACKEND = ROOT / "backend"


def collect(*args: str) -> subprocess.CompletedProcess:
    """A real collection of this suite, in a process of its own. It touches no database."""
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *args],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        env={**os.environ, "SHARELO_ALLOW_CONCURRENT_TESTS": "1"},
    )


def ids(*args: str) -> list[str]:
    done = collect(*args)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return [line for line in done.stdout.splitlines() if line.startswith("tests/")]


def side_by_side(*args: str) -> list[list[str]]:
    """Everything, part 1 and part 2, collected at the same time: each takes seconds."""
    with ThreadPoolExecutor(3) as pool:
        asked = [(), ("--part=1/2",), ("--part=2/2",)]
        return list(pool.map(lambda part: ids(*args, *part), asked))


def test_every_test_is_in_exactly_one_part():
    """KEY. A test in no part would be lost without a word."""
    everything, first, second = side_by_side()
    assert len(everything) > 7000
    assert not set(first) & set(second)
    assert sorted(first + second) == sorted(everything)
    # A file stays whole: its tests share the data built for it.
    files = [{line.split("::")[0] for line in part} for part in (first, second)]
    assert files[0] and files[1] and not files[0] & files[1]


def test_the_serial_tests_are_split_too():
    everything, first, second = side_by_side("-m", "serial")
    assert everything and sorted(first + second) == sorted(everything)


def test_one_part_of_one_is_everything():
    file = "tests/test_params.py"
    assert ids("--part=1/1", file) == ids(file) != []


@pytest.mark.parametrize("part", ["3/2", "0/2", "x", "1", "1/0", "-1/2"])
def test_an_invalid_part_is_refused(part):
    done = collect(f"--part={part}", "tests/test_params.py")
    assert done.returncode == 4
    assert "--part" in done.stderr
    assert not re.search(r"^tests/", done.stdout, re.M)


def test_a_file_without_a_time_is_still_run():
    from tests.parts import assign

    seconds = {"a": 100.0, "b": 60.0, "c": 50.0}
    parts = assign(["a", "b", "c", "new"], seconds, 2)
    assert set(parts) == {"a", "b", "c", "new"} and set(parts.values()) == {1, 2}
    assert assign(["new"], {}, 2) == {"new": 1}


def test_parts_do_not_depend_on_the_order_of_the_files():
    from tests.parts import assign

    seconds = {name: 10.0 for name in "abcdef"}
    assert assign(list("abcdef"), seconds, 3) == assign(list("fedcba"), seconds, 3)


def test_parts_are_even():
    from tests.parts import SECONDS, assign

    seconds = json.loads(SECONDS.read_text())
    load = {1: 0.0, 2: 0.0}
    for file, part in assign(list(seconds), seconds, 2).items():
        load[part] += seconds[file]
    assert abs(load[1] - load[2]) < 0.1 * max(load.values())
