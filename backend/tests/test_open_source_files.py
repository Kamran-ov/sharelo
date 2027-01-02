"""Ticket 092: the repository is public. The texts a stranger opens first lead somewhere, the work
of others keeps its notices, and no fixture, ticket or doc holds a real bank reference."""

import json
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.reads_docs

ROOT = Path(__file__).resolve().parents[2]
TEXTS = ("README.md", "SECURITY.md", "CONTRIBUTING.md", "docs/import.md")
NOTICES = ROOT / "frontend" / "public" / "third-party-notices.txt"
# In the lock file without `dev`, but only types: nothing of them is in the built app.
TYPES_ONLY = {"@types/prop-types", "@types/react", "csstype"}
INVENTED = "90000000"
REFERENCE = re.compile(r"CARD_TRANSACTION-(\d+)")


def anchors(markdown: str) -> set[str]:
    """The `#heading` names GitHub gives a file: lower case, no punctuation, spaces to hyphens."""
    text = re.sub(r"^```.*?^```", "", markdown, flags=re.M | re.S)
    found: set[str] = set()
    for title in re.findall(r"^#+ (.+)$", text, re.M):
        slug = re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")
        name, n = slug, 0
        while name in found:
            n += 1
            name = f"{slug}-{n}"
        found.add(name)
    return found


def broken_links(page: Path) -> list[str]:
    bad = []
    for target in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
        if re.match(r"https?://", target):
            continue  # opened by hand for the REPORT: a test must not depend on the network
        name, _, heading = target.partition("#")
        file = page.parent / name if name else page
        if not file.exists() or (heading and heading not in anchors(file.read_text())):
            bad.append(target)
    return bad


@pytest.mark.parametrize("name", TEXTS)
def test_links_in_the_root_texts_lead_somewhere(name):
    assert broken_links(ROOT / name) == []


def test_a_planted_broken_link_is_found(tmp_path):
    (tmp_path / "other.md").write_text("# Here it is: 8. Yes\n")
    page = tmp_path / "page.md"
    page.write_text(
        "[a](other.md) [b](other.md#here-it-is-8-yes) ![c](no.png)\n"
        "[d](other.md#nowhere) [e](#mine)\n# Mine\n"
    )
    assert broken_links(page) == ["no.png", "other.md#nowhere"]


def real_references(text: str) -> list[str]:
    return [number for number in REFERENCE.findall(text) if not number.startswith(INVENTED)]


def test_bank_references_are_invented():
    """A bank's own numbers begin otherwise, so an export pasted in later is noticed."""
    listed = subprocess.run(
        ["git", "grep", "-lIE", "CARD_TRANSACTION-[0-9]"], cwd=ROOT, capture_output=True, text=True
    )
    files = listed.stdout.split()
    assert "backend/tests/fixtures/banks/wise_split_payments.csv" in files, listed.stderr
    # Only the names of the files: the output of a failing test must not repeat a real number.
    assert [f for f in files if real_references((ROOT / f).read_text())] == []


def test_a_planted_real_reference_is_found():
    invented, real = f"CARD_TRANSACTION-{INVENTED}11", "CARD_TRANSACTION-" + "1234567890"
    assert real_references(f"{invented},{real},CARD_TRANSACTION-…") == ["1234567890"]


@pytest.mark.parametrize(
    ("backend", "frontend"),
    [
        ("banks/wise_split_payments.csv", "wise_split_payments.csv"),
        ("splitwise_csv/full_export.csv", "splitwise_full_export.csv"),
    ],
)
def test_fixture_copies_are_equal(backend, frontend):
    ours = ROOT / "backend" / "tests" / "fixtures" / backend
    assert ours.read_bytes() == (ROOT / "frontend" / "e2e" / "fixtures" / frontend).read_bytes()


def without_notice(packages: dict, notices: str) -> list[str]:
    named = set(notices.splitlines())
    shipped = {
        path.rpartition("node_modules/")[2]
        for path, info in packages.items()
        if path and not info.get("dev")
    }
    return sorted(shipped - TYPES_ONLY - named)


def test_every_package_in_the_web_app_has_its_notice():
    packages = json.loads((ROOT / "frontend" / "package-lock.json").read_text())["packages"]
    notices = NOTICES.read_text()
    assert without_notice(packages, notices) == []
    # The same check names a package that has none.
    assert without_notice(packages, notices.replace("\nreact-router\n", "\n")) == ["react-router"]


def test_licence_is_mit_everywhere():
    assert (ROOT / "LICENSE").read_text().startswith("MIT License\n\nCopyright (c) 2026 ")
    frontend = ROOT / "frontend"
    assert json.loads((frontend / "package.json").read_text())["license"] == "MIT"
    lock = json.loads((frontend / "package-lock.json").read_text())
    assert lock["packages"][""]["license"] == "MIT"
