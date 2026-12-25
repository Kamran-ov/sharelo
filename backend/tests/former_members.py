"""Everyone who once saw the Rome group and must not any more (067), each with the session they
had then. Members are never removed, so these four are all the ways to become a former member."""

from rest_framework.test import APIClient

from accounts.services.account import delete_account
from accounts.services.auth import register
from ledger.models import Member
from ledger.services import groups

KINDS = ("released guest", "deleted account", "ended guest", "ended account")
PASSWORD = "correct-horse-battery-9"  # noqa: S105


def guest_session(world, name: str) -> tuple[APIClient, Member]:
    client = APIClient()
    url = f"/api/join/{world.rome.share_token}/"
    joined = client.post(url, {"display_name": name}, format="json")
    assert joined.status_code == 200, joined.content
    return client, Member.objects.get(pk=joined.json()["member_id"])


def account_session(world, email: str, name: str) -> tuple[APIClient, Member]:
    profile = register(email, PASSWORD, name)
    member = groups.join_group_by_token(world.rome.share_token, name, profile)
    client = APIClient()
    client.force_login(profile.user)
    return client, member


def open_sessions(world) -> dict[str, tuple[APIClient, Member]]:
    """The four, while they still belong to Rome and have it open."""
    found = {
        "released guest": guest_session(world, "Rae"),
        "deleted account": account_session(world, "del@example.com", "Del"),
        "ended guest": guest_session(world, "Gil"),
        "ended account": account_session(world, "eve@example.com", "Eve"),
    }
    for client, _ in found.values():
        assert client.get(f"/api/groups/{world.rome.id}/").status_code == 200
    return found


def leave(world, sessions: dict[str, tuple[APIClient, Member]]) -> None:
    groups.release_guest(sessions["released guest"][1])
    delete_account(sessions["deleted account"][1].profile, [])
    world.rome.refresh_from_db()
    ann = world.member(world.a, world.rome)
    for kind in ("ended guest", "ended account"):
        groups.end_access(world.rome, ann, sessions[kind][1].id)
