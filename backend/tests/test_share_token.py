"""067: `share_token` is a secret that changes, never an identity. Groups are named by id."""

import re

import pytest
from django.core.management import call_command

from ledger.management.commands import e2e_reset
from ledger.models import Expense, Group
from ledger.services import groups
from tests.export_kit import export_text
from tests.source_scan import BACKEND, backend_sources
from tests.test_api_splitwise_csv import home_csv, people_of, post
from tests.test_bug_classes import e2e_db  # noqa: F401  (a fixture)

# path -> what it does with the token. Everything here takes the token of this moment.
READERS = {
    "accounts/services/access.py": "links a session opened: a replaced one invites nobody",
    "ledger/api/serializers.py": "declares the field",
    "ledger/api/views.py": "the join page, and the link shown to members",
    "ledger/management/commands/e2e_reset.py": "test data: tokens it set in the same run",
    "ledger/management/export_seed.py": "test data: joins right after creating",
    "ledger/management/operator_seed.py": "test data: joins right after creating",
    "ledger/management/year_review_seed.py": "test data: joins right after creating",
    "ledger/models.py": "the column",
    "ledger/services/groups.py": "join, claim and replace",
    "sharelo/demo/household.py": "invented data: joins right after creating",
    "sharelo/demo/rules.py": "whether a link is one of the demo's own: 404 before the refusal",
}


def readers(files: dict[str, str]) -> set[str]:
    return {path for path, text in files.items() if re.search(r"\bshare_token\b", text)}


def test_only_the_listed_files_read_the_share_token():
    files = {
        s.path: (BACKEND / s.path).read_text()
        for s in backend_sources()
        if not s.path.startswith("tests/") and "/migrations/" not in s.path
    }
    assert readers(files) == set(READERS)
    assert not any("natural_key" in text for text in files.values())


def test_the_guard_sees_a_planted_reader():
    assert readers({"importers/new.py": "Group.objects.get(share_token=t)"}) == {"importers/new.py"}


@pytest.mark.django_db
def test_the_account_export_names_the_group_after_a_replace(world, api_a):
    old = world.rome.share_token
    token = groups.replace_share_link(world.rome)
    assert Group.objects.get(pk=world.rome.pk).share_token == token != old
    export = export_text(api_a.get("/api/account/export"))
    assert b'"name": "Rome"' in export
    assert old.encode() not in export and token.encode() not in export


@pytest.mark.django_db
def test_a_splitwise_import_continues_in_the_group_after_a_replace(world, api_a):
    """The row ids hold the group's id (ADR 006): the same file adds nothing a second time."""
    first = post(api_a, world.home, "import", home_csv(), people_of(world))
    assert first.status_code in (200, 201), first.content
    rows = Expense.objects.filter(group=world.home).count()
    assert rows > 0
    groups.replace_share_link(world.home)
    post(api_a, world.home, "import", home_csv(), people_of(world))
    assert Expense.objects.filter(group=world.home).count() == rows


@pytest.mark.django_db
def test_e2e_reset_finds_its_groups_after_a_replace(e2e_db):  # noqa: F811
    """It looks Rome up by a fixed token, which it sets itself at the start of every run."""
    call_command("e2e_reset")
    rome = Group.objects.get(share_token=e2e_reset.ROME_TOKEN)
    groups.replace_share_link(rome)
    assert not Group.objects.filter(share_token=e2e_reset.ROME_TOKEN).exists()
    call_command("e2e_reset", "--with-insights")
    rome = Group.objects.get(share_token=e2e_reset.ROME_TOKEN)
    assert rome.expenses.exists()
