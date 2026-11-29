"""Ticket 037: packages resolve the same everywhere — exact backend pins, `npm ci` only."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
REQUIREMENT_FILES = [BACKEND / "requirements.txt", BACKEND / "requirements-dev.txt"]

PINNED = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?==[A-Za-z0-9.+!_-]+(\s*;\s*[^#]+)?$"
)
INCLUDE = "-r requirements.txt"


def requirement_problems(lines: list[str]) -> list[str]:
    """Every line that is not a comment, blank, the one include, or `name[extras]==version
    [; marker]`. Ranges, bare names, URLs, editables and `===` are refused."""
    problems = []
    for number, raw in enumerate(lines, 1):
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or line == INCLUDE:
            continue
        if "===" in line or not PINNED.match(line):
            problems.append(f"line {number}: {raw.strip()!r} is not an exact ==pin")
    return problems


def test_every_backend_requirement_is_pinned_exactly():
    for path in REQUIREMENT_FILES:
        assert requirement_problems(path.read_text().splitlines()) == [], path.name


def test_a_range_specifier_is_refused():
    refused = [
        "Django>=5.1",
        "ruff",
        "x~=1.0",
        "x==1.0,<2",
        "-e .",
        "x!=1.0",
        "x===1.0",
        "x @ https://example.test/x.whl",
        "-r other.txt",
    ]
    for line in refused:
        assert len(requirement_problems([line])) == 1, line
    allowed = [
        "x==1.0",
        "psycopg[binary]==3.3.9",
        "tomli==2.0.1; python_version < '3.11'",
        INCLUDE,
        "# comment",
        "",
        "requests==2.34.2  # why",
    ]
    assert requirement_problems(allowed) == []


NPM_FILES = [
    ROOT / "Makefile",
    ROOT / "Dockerfile",
    ROOT / "frontend" / "Dockerfile",
    *sorted((ROOT / ".github" / "workflows").glob("*.yml")),
    *sorted(p for p in (ROOT / "scripts").iterdir() if p.is_file() and p.suffix != ".pyc"),
]
NPM_INSTALL = re.compile(r"\bnpm\s+(install|i|add)\b")


def npm_install_lines(text: str) -> list[str]:
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if not line.startswith("#") and NPM_INSTALL.search(line)]


def test_frontend_installs_use_npm_ci_everywhere():
    found_ci = 0
    for path in NPM_FILES:
        text = path.read_text()
        assert npm_install_lines(text) == [], path
        found_ci += len(re.findall(r"\bnpm\s+ci\b", text))
    assert found_ci >= 3  # Makefile, Dockerfile, frontend/Dockerfile: the scan is not empty
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text())
    assert lock["lockfileVersion"] >= 2
    # The scanner itself catches a planted install.
    assert npm_install_lines("RUN npm install\nRUN npm ci\n# never npm install\n  npm i -D x") == [
        "RUN npm install",
        "npm i -D x",
    ]
