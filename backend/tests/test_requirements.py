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


# ---- 074: the tools that build and test the frontend ----

Version = tuple[int, int, int]


def version(text: str) -> Version:
    major, minor, patch = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text).groups()
    return int(major), int(minor), int(patch)


# The versions `npm audit` named on 2026-12-30: lowest one, first good one. New findings are not
# known here; run `npm audit` for those (docs/testing.md "Updating a dependency").
FINDINGS = {
    "vite": ("0.0.0", "6.4.6"),
    "vitest": ("0.0.0", "4.1.11"),
    "@vitest/mocker": ("2.1.0", "4.1.12"),
    "esbuild": ("0.0.0", "0.24.3"),
    "tinypool": ("0.0.0", "2.1.2"),
    "parse5": ("7.0.0", "8.1.1"),
    "glob": ("9.0.0", "13.0.8"),
    "minimatch": ("7.0.0", "11.0.8"),
}


# workbox-build 7.4.1, the newest, asks for this glob; it lists the files of our own build with it
# and nothing of it is shipped. Why there is no override: docs/testing.md "Updating a dependency".
_IN_WORKBOX = "node_modules/workbox-build/node_modules/"
ACCEPTED = [f"{_IN_WORKBOX}glob 11.1.0", f"{_IN_WORKBOX}minimatch 10.2.6"]


def has_finding(name: str, installed: str) -> bool:
    lowest, good = FINDINGS[name]
    return version(lowest) <= version(installed) < version(good)


def locked_packages() -> dict[str, dict]:
    return json.loads((ROOT / "frontend" / "package-lock.json").read_text())["packages"]


def test_no_build_or_test_tool_is_a_version_with_a_known_finding():
    """KEY (074). Every copy counts: a package can be in the lock file several times. Equal, not
    "at most": an accepted finding that is gone has to leave the list."""
    copies = [
        (path, path.split("node_modules/")[-1], package["version"])
        for path, package in locked_packages().items()
        if path.split("node_modules/")[-1] in FINDINGS
    ]
    assert {"vite", "vitest", "glob"} <= {name for _, name, _ in copies}
    assert [
        f"{path} {installed}" for path, name, installed in copies if has_finding(name, installed)
    ] == ACCEPTED


def test_a_version_inside_a_finding_is_recognised():
    for name, bad in (("vite", "6.4.5"), ("glob", "13.0.7"), ("minimatch", "10.2.6")):
        assert has_finding(name, bad), name
    for name, good in (("vite", "6.4.6"), ("glob", "15.0.20"), ("minimatch", "5.1.9")):
        assert not has_finding(name, good), name


# Every place that says which Node runs vitest. The root Dockerfile is not one: it only builds.
NODE_FOR_TESTS = [
    (ROOT / ".github" / "workflows" / "ci.yml", re.compile(r'node-version:\s*"?([^"\s]+)"?')),
    (ROOT / "frontend" / "Dockerfile", re.compile(r"^FROM node:(\S+)", re.MULTILINE)),
]


def lowest_node(asked: str) -> Version | None:
    """The lowest Node that `^22.22.2` or `22.24.0-slim` can give; None when it is left open."""
    found = re.fullmatch(r"\^?(\d+\.\d+\.\d+)(-slim)?", asked)
    return version(found[1]) if found else None


def test_vitest_runs_on_a_node_that_jsdom_accepts():
    """KEY (074). npm only warns about a Node that is too old, so nothing else would say it."""
    engines = locked_packages()["node_modules/jsdom"]["engines"]["node"]
    floors = [version(v) for v in re.findall(r"\d+\.\d+\.\d+", engines)]
    problems = []
    for path, pattern in NODE_FOR_TESTS:
        asked = pattern.findall(path.read_text())
        assert asked, path
        for text in asked:
            node = lowest_node(text)
            if node is None:
                problems.append(f"{path.name}: {text!r} does not say a lowest version")
            elif not any(node[0] == floor[0] and node >= floor for floor in floors):
                problems.append(f"{path.name}: {text!r} is not in {engines!r}")
    assert problems == []


def test_a_node_without_a_lowest_version_is_recognised():
    assert lowest_node("22") is None
    assert lowest_node("22-slim") is None
    assert lowest_node("^22.22.2") == (22, 22, 2)
    assert lowest_node("22.24.0-slim") == (22, 24, 0)
