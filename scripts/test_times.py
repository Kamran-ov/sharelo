#!/usr/bin/env python3
"""How long the tests took, from the JUnit reports of pytest and vitest (ticket 089).

    test_times.py report.xml...    total and the slowest tests, for the summary of the run
    test_times.py --write-parts [--serial s.xml] report.xml...    renew tests/part_seconds.json

Exits 1 when one test took longer than the limit, or when there is nothing to read: a guard that
saw no test is not green. CI only (docs/testing.md "Slow tests"): a busy laptop gives false alarms.
"""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ElementTree
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

LIMIT = 30.0
PARTS = Path(__file__).resolve().parents[1] / "backend" / "tests" / "part_seconds.json"
WORKERS = 4  # of a CI machine: a `serial` test keeps all of them waiting


class Test(NamedTuple):
    name: str
    seconds: float
    setup: float | None  # pytest only


def _name(case: ElementTree.Element) -> str:
    where = case.get("classname", "")
    # pytest writes tests.test_x or tests.test_x.TestClass, vitest the path of the file.
    if match := re.fullmatch(r"((?:\w+\.)*test_\w+)((?:\.\w+)*)", where):
        where = match[1].replace(".", "/") + ".py" + match[2].replace(".", "::")
    return f"{where}::{case.get('name')}"


def read(path: str) -> list[Test]:
    found = []
    for case in ElementTree.parse(path).iter("testcase"):
        setup = case.find("properties/property[@name='setup']")
        own = None if setup is None else float(setup.get("value", 0))
        found.append(Test(_name(case), float(case.get("time", 0)), own))
    return found


def slowest(tests: list[Test], count: int) -> list[Test]:
    return sorted(tests, key=lambda t: -t.seconds)[:count]


def _table(tests: list[Test], count: int) -> list[str]:
    rows = [f"| Seconds | of it set-up | The {count} slowest |", "|---|---|---|"]
    for test in slowest(tests, count):
        setup = "" if test.setup is None else f"{test.setup:.1f}"
        name = test.name.replace("|", "\\|").replace("`", "'")
        rows.append(f"| {test.seconds:.1f} | {setup} | `{name}` |")
    return rows


def _tell(lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as file:
            file.write(text + "\n")


def check(reports: list[str], limit: float, top: int) -> int:
    tests: list[Test] = []
    unread = []
    for path in reports:
        try:
            tests += read(path)
        except (OSError, ElementTree.ParseError) as error:
            # The serial tests do not run when a parallel one failed: show the others all the same.
            unread.append(f"Slow tests: {path} cannot be read ({error}).")
    if unread:
        _tell(unread)
    if not tests:
        _tell([f"Slow tests: no test in {', '.join(reports)}."])
        return 1
    total = sum(test.seconds for test in tests)
    slow = [test for test in slowest(tests, len(tests)) if test.seconds > limit]
    told = [
        f"{t.name} took {t.seconds:.1f} s; the limit for one test is {limit:g} s. "
        'Make it faster, or split it (docs/testing.md "Slow tests").'
        for t in slow
    ]
    head = f"**{len(tests)} tests, {total:.0f} s** of test time (they run side by side)"
    _tell([head, "", *_table(tests, top), *([""] if told else []), *told])
    for line in told:
        print("::error::" + line.replace("%", "%25"))
    return 1 if slow or unread else 0


def write_parts(reports: list[str], serial: list[str]) -> int:
    seconds: dict[str, float] = defaultdict(float)
    for paths, weight in ((reports, 1), (serial, WORKERS)):
        for path in paths:
            for test in read(path):
                seconds[Path(test.name.split("::")[0]).name] += weight * test.seconds
    if not seconds:
        print("no test in the reports; nothing written")
        return 1
    rounded = {file: round(value, 1) for file, value in sorted(seconds.items())}
    PARTS.write_text(json.dumps(rounded, indent=1) + "\n")
    print(f"{PARTS}: {len(rounded)} files")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reports", nargs="+")
    parser.add_argument("--limit", type=float, default=LIMIT)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--write-parts", action="store_true")
    parser.add_argument("--serial", action="append", default=[])
    args = parser.parse_args(argv)
    if args.write_parts:
        return write_parts(args.reports, args.serial)
    return check(args.reports, args.limit, args.top)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
