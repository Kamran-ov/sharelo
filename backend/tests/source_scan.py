"""Ticket 044: the backend's own source as parsed trees, for guard tests that read code.

Scans every non-test `.py` under `backend/` (tests are allowed to do what the guards forbid).
"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"tests", "__pycache__", ".venv", "node_modules"}


@dataclass(frozen=True)
class Source:
    path: str  # relative to backend/, e.g. "ledger/services/budgets.py"
    text: str

    @property
    def tree(self) -> ast.Module:
        return ast.parse(self.text, self.path)

    def line(self, lineno: int) -> str:
        return self.text.splitlines()[lineno - 1].strip()

    @property
    def is_migration(self) -> bool:
        return "/migrations/" in f"/{self.path}"


def backend_sources() -> Iterator[Source]:
    for file in sorted(BACKEND.rglob("*.py")):
        rel = file.relative_to(BACKEND)
        if SKIP_DIRS & set(rel.parts[:-1]) or rel.name == "conftest.py":
            continue
        yield Source(rel.as_posix(), file.read_text(encoding="utf-8"))


def calls(tree: ast.AST) -> Iterator[ast.Call]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield node
