"""095 KEY 5: a photo is read only through the group and the expense it belongs to."""

import pytest

from ledger.services import receipts
from tests import ai_kit
from tests.ai_kit import ready, send_photo, stored_photo
from tests.pantry_kit import iso

pytestmark = pytest.mark.django_db


@pytest.fixture
def photos(world):
    """Ann is in Home and Rome; Cyd is only in her own group."""
    from ledger.services import groups

    cyds = groups.create_group(world.c, "Cyd's", "EUR", as_main=True)
    ready(world.a, world.c)
    return {
        "home": stored_photo(world.home, world.member(world.a, world.home), world.groceries),
        "rome": stored_photo(world.rome, world.member(world.a, world.rome), world.groceries),
        "cyd": stored_photo(cyds, world.member(world.c, cyds), world.groceries),
    }


def test_a_photo_of_another_group_is_not_read(world, photos, claude):
    ann = world.login(world.a)
    (home_expense, _), (rome_expense, rome_row) = photos["home"], photos["rome"]
    cyd_expense, cyd_row = photos["cyd"]
    missing = ann.post(ai_kit.read_url(type(world.home)(id=999_999), cyd_expense, cyd_row))
    assert missing.status_code == 404
    wrong = {
        "a group that is not hers": (cyd_expense.group, cyd_expense, cyd_row),
        "her group, their expense": (world.home, cyd_expense, cyd_row),
        "her expense, their photo": (world.home, home_expense, cyd_row),
        "her other group's photo": (world.home, home_expense, rome_row),
        "her other group's expense": (world.home, rome_expense, rome_row),
    }
    for why, address in wrong.items():
        answer = ann.post(ai_kit.read_url(*address))
        assert (answer.status_code, answer.content) == (404, missing.content), why
    assert claude.requests == []
    # The companion: each through its own address.
    assert ann.post(ai_kit.read_url(world.home, *photos["home"])).status_code == 200
    assert ann.post(ai_kit.read_url(world.rome, *photos["rome"])).status_code == 200


def test_a_deleted_photo_is_not_read(world, photos, claude):
    ann = world.login(world.a)
    expense, row = photos["home"]
    receipts.remove_receipt(row)
    assert ann.post(ai_kit.read_url(world.home, expense, row)).status_code == 404
    assert claude.requests == []


def test_a_reading_of_another_group_cannot_be_confirmed(world, photos, claude):
    uid = send_photo(world.login(world.c), photos["cyd"][0].group).json()["uid"]
    put = [{"item": str(uid), "name": "Milk", "line": 0}]
    ann, body = world.login(world.a), {"on": iso(0), "put": put, "finish": []}
    for group in (world.home, photos["cyd"][0].group):
        assert ann.post(ai_kit.confirm_url(group, uid), body, format="json").status_code == 404
    cyd = world.login(world.c)
    own = ai_kit.confirm_url(photos["cyd"][0].group, uid)
    assert cyd.post(own, body, format="json").status_code == 200
