"""Copies of the receipt files, driven by a backup's figures (070, ADR 028; the figures are 068's).

No database here: what a backup names is in its `sharelo-<day>.json`. One copy of each file is
enough for every backup, because a file never changes.
"""

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ledger.services.receipts import FILE_NAME

_DUMP = re.compile(r"sharelo-\d{4}-\d{2}-\d{2}\.dump")


@dataclass(frozen=True)
class Named:
    id: int
    name: str
    bytes: int
    sha256: str


@dataclass
class Copied:
    total: int = 0
    new: int = 0
    problems: list[str] = field(default_factory=list)


def named_in(figures: Path) -> list[Named]:
    """The files a backup names. One from before 070 names none; a name that is not one of ours
    is refused, because it becomes a path."""
    rows = [Named(*row) for row in json.loads(figures.read_text()).get("files", [])]
    for row in rows:
        if not FILE_NAME.fullmatch(row.name):
            raise ValueError(f"receipt {row.id}: not a file name")
    return rows


def _sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def wrong_with(row: Named, folder: Path) -> str | None:
    path = folder / row.name
    if not path.is_file():
        return f"receipt {row.id}: missing"
    size = path.stat().st_size
    if size != row.bytes:
        return f"receipt {row.id}: {size} bytes instead of {row.bytes}"
    if _sha256(path) != row.sha256:
        return f"receipt {row.id}: the content changed"
    return None


def check(rows: list[Named], folder: Path) -> list[str]:
    return [problem for row in rows if (problem := wrong_with(row, folder))]


def copy_files(rows: list[Named], source: Path, target: Path) -> Copied:
    """Bring the named files that `target` does not have. Never replaces one: a copy with the
    right size stays (the weekly check reads the content), any other is reported."""
    done = Copied(total=len(rows))
    for row in rows:
        there = target / row.name
        if there.is_file():
            if there.stat().st_size != row.bytes:
                done.problems.append(wrong_with(row, target) or "")
            continue
        problem = wrong_with(row, source)
        if problem:
            done.problems.append(problem)
            continue
        _copy(source / row.name, there)
        done.new += 1
    return done


def copy_everything(source: Path, target: Path) -> Copied:
    """For a dump without figures: every receipt file there is."""
    names = sorted(p.name for p in source.iterdir() if FILE_NAME.fullmatch(p.name))
    done = Copied(total=len(names))
    for name in names:
        if not (target / name).is_file():
            _copy(source / name, target / name)
            done.new += 1
    return done


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.partial")
    try:
        shutil.copyfile(source, partial)
        partial.chmod(0o600)
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)


def prune(backups: Path, folder: Path) -> list[str]:
    """Remove the copies no kept backup names, and say which. One backup whose figures are
    missing or unreadable, or no backup at all, and nothing is removed."""
    dumps = [p for p in backups.glob("sharelo-*.dump") if _DUMP.fullmatch(p.name)]
    if not dumps or not folder.is_dir():
        return []
    needed: set[str] = set()
    for dump in dumps:
        try:
            needed |= {row.name for row in named_in(dump.with_suffix(".json"))}
        except (OSError, ValueError, TypeError, AttributeError):
            return []
    names = {p.name for p in folder.iterdir() if FILE_NAME.fullmatch(p.name)}
    gone = sorted(names - needed)
    for name in gone:
        (folder / name).unlink()
    return gone
