"""067: `share_token` is a secret that changes, never an identity. Groups are named by id."""

import re

import pytest

from ledger.models import Group
from ledger.services import groups
from tests.source_scan import BACKEND, backend_sources

# path -> what it does with the token. Everything here takes the token of this moment.
READERS = {
    "accounts/services/access.py": "links a session opened: a replaced one invites nobody",
    "ledger/api/serializers.py": "declares the field",
    "ledger/api/views.py": "the join page, and the link shown to members",
    "ledger/management/commands/e2e_reset.py": "test data: tokens it set in the same run",
    "ledger/management/year_review_seed.py": "test data: joins right after creating",
    "ledger/models.py": "the column",
    "ledger/services/groups.py": "join, claim and replace",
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
def test_a_group_is_found_as_before_after_its_link_was_replaced(world, api_a):
    old = world.rome.share_token
    token = groups.replace_share_link(world.rome)
    assert Group.objects.get(pk=world.rome.pk).share_token == token != old
    export = b"".join(api_a.get("/api/account/export").streaming_content)
    assert b'"name": "Rome"' in export
    assert old.encode() not in export and token.encode() not in export
    csv = (BACKEND / "tests/fixtures/splitwise_csv").glob("*.csv")
    from django.core.files.uploadedfile import SimpleUploadedFile

    file = SimpleUploadedFile("a.csv", next(iter(sorted(csv))).read_bytes())
    r = api_a.post(
        f"/api/groups/{world.rome.id}/splitwise-csv/preview", {"file": file}, format="multipart"
    )
    assert r.status_code == 200, r.content
