"""095 KEY 6: what leaves the server, field by field."""

import base64
import io
import json

import pytest
from PIL import Image

from ledger.models import Expense, Group, Member
from tests import ai_kit
from tests.ai_kit import KEY, ready, stored_photo
from tests.pantry_kit import mark, pack
from tests.receipts_kit import GPS_TAGS, MARK, encoded, exif, picture
from tests.shopping_kit import put

pytestmark = pytest.mark.django_db
SECRET = "Zqxprivate"


@pytest.fixture
def sent(world, claude):
    """Everything around the photo holds a marker; the three products do not."""
    ready(world.a)
    world.a.user.email = f"{SECRET}@example.com"
    world.a.user.save()
    type(world.a).objects.update(display_name=f"{SECRET} person")
    Member.objects.filter(group=world.home, profile=world.b).update(display_name=f"{SECRET} Bea")
    put(world.home, "a", "Oat milk", "ticked", note=f"{SECRET} note")
    pack(world.home, "p", "Basmati rice")
    mark(world.home, "Dish soap", food=False)
    put(world.rome, "r", f"{SECRET} of Rome")
    raw = encoded(picture(1000, 1400), exif=exif())
    assert any(tag in raw for tag in GPS_TAGS)
    expense, row = stored_photo(world.home, world.member(world.a, world.home), world.groceries, raw)
    Expense.objects.filter(pk=expense.pk).update(description=SECRET, notes=SECRET)
    Group.objects.filter(pk=world.home.pk).update(name=f"{SECRET} group")
    assert world.login(world.a).post(ai_kit.read_url(world.home, expense, row)).status_code == 200
    [request] = claude.requests
    return request


def test_only_the_photo_and_product_names_are_sent(sent):
    from pantry.services import receipt_reading as reading

    body = json.loads(sent.content)
    [photo_block, names_block] = body["messages"][0]["content"]
    data = photo_block["source"].pop("data")
    names = json.loads(names_block["text"].removeprefix(reading.NAMES_ARE))
    assert sorted(names) == ["Basmati rice", "Dish soap", "Oat milk"]
    assert body == {
        "model": "claude-haiku-5-5",
        "max_tokens": 16_000,
        "system": reading.INSTRUCTION,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg"}},
                    {"type": "text", "text": names_block["text"]},
                ],
            }
        ],
        "output_config": {
            "effort": "medium",
            "format": {"type": "json_schema", "schema": reading.SCHEMA},
        },
    }
    raw = base64.b64decode(data)
    assert Image.open(io.BytesIO(raw)).size == (1000, 1400)
    assert MARK not in raw and not any(tag in raw for tag in GPS_TAGS)


def test_no_private_word_is_in_the_body_the_address_or_the_headers(sent):
    assert str(sent.url) == "https://api.anthropic.com/v1/messages"
    everything = sent.content.decode() + str(sent.url) + str(sent.headers.multi_items())
    assert SECRET not in everything
    # What the SDK adds says something about the server's software and nothing about a person.
    own = {"x-api-key", "authorization"}
    known = {
        *("accept", "accept-encoding", "anthropic-version", "connection", "content-length"),
        *("content-type", "host", "user-agent"),
    }
    names = {n for n in sent.headers if not n.startswith("x-stainless-")}
    assert names - known <= own and KEY in everything
    assert sent.headers["user-agent"].startswith("Sharelo/")
