"""070, KEY: who can open a receipt, and what a stored photo still says."""

import io
import uuid

import pytest
from django.conf import settings
from PIL import Image
from rest_framework.test import APIClient

from ledger.models import Receipt
from tests.former_members import KINDS, leave, open_sessions
from tests.receipts_kit import (
    CARRIERS,
    GPS_TAGS,
    MARK,
    WITH_GPS,
    XMP,
    body,
    photo,
    upload,
)
from tests.test_api_access import rome_ids  # noqa: F401

pytestmark = pytest.mark.django_db

WAYS = ("", "?size=preview", "?download=1")


def stored(row: Receipt) -> bytes:
    return (settings.RECEIPTS_DIR / row.file_name).read_bytes()


def test_a_receipt_opens_only_for_people_who_can_see_its_expense(
    world,
    api_a,
    api_c,
    rome_ids,  # noqa: F811
):
    """KEY 1. The full address is known to everybody who asks here."""
    sessions = open_sessions(world)
    made = upload(api_a, rome_ids["g"], rome_ids["e"], photo())
    assert made.status_code == 201, made.content
    row = Receipt.objects.get(public_id=made.json()["id"])
    base = f"/api/groups/{rome_ids['g']}/expenses/{rome_ids['e']}/receipts/"
    url = f"{base}{made.json()['id']}/"
    leave(world, sessions)

    # The people who may: a member and a guest member.
    for client in (api_a, world.guest_client()):
        for way in WAYS:
            r = client.get(url + way)
            assert r.status_code == 200, way
            got = body(r)
            Image.open(io.BytesIO(got)).load()
            if way != "?size=preview":
                assert got == stored(row)

    strangers = {"signed out": APIClient(), "member of another group": api_c}
    strangers |= {kind: client for kind, (client, _) in sessions.items()}
    assert len(strangers) == 2 + len(KINDS)
    let_in = []
    for who, client in strangers.items():
        gone = client.get(f"/api/groups/999999/expenses/1/receipts/{uuid.uuid4()}/")
        for way in WAYS:
            r = client.get(url + way)
            if (r.status_code, body(r)) != (404, gone.content):
                let_in.append((who, way, r.status_code))
    assert let_in == []


@pytest.mark.parametrize("carrier", CARRIERS)
def test_no_photo_keeps_its_location(world, api_a, rome_ids, carrier):  # noqa: F811
    """KEY 2. Sent straight to the API, as no browser of ours would send it."""
    raw = CARRIERS[carrier]()
    assert MARK in raw
    if carrier in WITH_GPS:
        assert any(tag in raw for tag in GPS_TAGS)

    made = upload(api_a, rome_ids["g"], rome_ids["e"], raw)
    assert made.status_code == 201, made.content
    base = f"/api/groups/{rome_ids['g']}/expenses/{rome_ids['e']}/receipts/{made.json()['id']}/"
    kept = {"on disk": stored(Receipt.objects.get(public_id=made.json()["id"]))}
    kept |= {way or "full": body(api_a.get(base + way)) for way in WAYS}
    for where, data in kept.items():
        found = [what for what in (MARK, XMP[:20], b"Exif", *GPS_TAGS) if what in data]
        assert found == [], where
        im = Image.open(io.BytesIO(data))
        im.load()
        assert dict(im.getexif()) == {}, where
