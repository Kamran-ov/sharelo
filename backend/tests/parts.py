"""Ticket 089: CI runs the backend tests in parts, on machines side by side (`--part=1/2`).

A part is a set of whole files, chosen by the seconds measured on CI (part_seconds.json, renewed by
`scripts/test_times.py --write-parts`). Without the option everything runs.
"""

import json
import re
from pathlib import Path
from statistics import median

import pytest

SECONDS = Path(__file__).with_name("part_seconds.json")


def assign(files: list[str], seconds: dict[str, float], count: int) -> dict[str, int]:
    """The part (1…count) of each file: the longest first, always to the part with the least.
    A file that was never measured counts as a usual one, so it is in a part too."""
    usual = median(seconds.values()) if seconds else 1.0
    load = dict.fromkeys(range(1, count + 1), 0.0)
    found = {}
    for file in sorted(set(files), key=lambda f: (-seconds.get(f, usual), f)):
        part = min(load, key=lambda p: (load[p], p))
        load[part] += seconds.get(file, usual)
        found[file] = part
    return found


def read(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"([1-9]\d?)/([1-9]\d?)", text)
    if not match or int(match[1]) > int(match[2]):
        raise pytest.UsageError(f"--part={text}: write it as 1/2 or 2/2")
    return int(match[1]), int(match[2])


def keep_part(config: pytest.Config, items: list[pytest.Item]) -> None:
    text = config.getoption("--part")
    if not text:
        return
    part, count = read(text)
    # All files of the suite, not only those collected now: `make test-backend PART=1/2` with one
    # file named must put it where the full run does.
    folder = SECONDS.parent
    files = [path.name for path in folder.glob("test_*.py")]
    parts = assign(files, json.loads(SECONDS.read_text()), count)
    mine = [item for item in items if parts[item.path.name] == part]
    config.hook.pytest_deselected(items=[item for item in items if item not in set(mine)])
    items[:] = mine
