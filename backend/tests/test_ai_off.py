"""095 KEY 1 and 2: who can use Claude at all."""

import os
import subprocess
import sys

import pytest
from django.conf import settings as django_settings
from rest_framework.test import APIClient

from tests import ai_kit
from tests.ai_kit import agree, ready, send_photo, stored_photo, switch_on
from tests.conftest import World

pytestmark = pytest.mark.django_db


@pytest.fixture
def there(world: World):
    """Ann's photo in Rome, where Gus is a guest."""
    type(world.rome).objects.update(pantry_on=True)
    return stored_photo(world.rome, world.member(world.a, world.rome), world.groceries)


def calls() -> int:
    from ai.models import AiCall

    return AiCall.objects.count()


def both(client, world, there) -> list[tuple[int, str]]:
    """The answers of the two ways to read a photo: (status, code)."""
    found = [client.post(ai_kit.read_url(world.rome, *there)), send_photo(client, world.rome)]
    return [(r.status_code, r.json().get("code", "")) for r in found]


def test_without_a_key_nothing_is_offered_and_nothing_is_called(world, there, claude, settings):
    ready(world.a)
    client = world.login(world.a)
    settings.ANTHROPIC_API_KEY = ""
    assert client.get("/api/me").json()["ai"] is None
    assert both(client, world, there) == [(403, "ai_off")] * 2
    assert (claude.requests, calls()) == ([], 0)
    assert APIClient().get("/api/about/").json()["ai_enabled"] is False
    # The companion: the same person, with a key.
    settings.ANTHROPIC_API_KEY = ai_kit.KEY
    assert client.get("/api/me").json()["ai"] == {"agreed": True}
    assert both(client, world, there) == [(200, "")] * 2
    assert len(claude.requests) == calls() == 1  # one photo, read once
    assert APIClient().get("/api/about/").json()["ai_enabled"] is True


def test_the_api_refuses_an_account_that_was_not_switched_on(world, there, claude):
    agree(world.a)  # agreeing is not enough
    client = world.login(world.a)
    assert client.get("/api/me").json()["ai"] is None
    assert both(client, world, there) == [(403, "ai_off")] * 2
    ready(world.b)
    guest = world.guest_client()
    assert guest.get("/api/me").json()["ai"] is None
    assert both(guest, world, there) == [(403, "ai_off")] * 2
    assert (claude.requests, calls()) == ([], 0)
    switch_on(world.a)
    assert both(client, world, there) == [(200, "")] * 2


def test_the_api_refuses_somebody_who_did_not_agree(world, there, claude):
    switch_on(world.a)
    client = world.login(world.a)
    assert client.get("/api/me").json()["ai"] == {"agreed": False}
    assert both(client, world, there) == [(409, "ai_consent_needed")] * 2
    assert (claude.requests, calls()) == ([], 0)
    agree(world.a)
    assert both(client, world, there) == [(200, "")] * 2


def test_the_operator_has_no_exception(world, there, claude):
    world.a.user.is_superuser = True
    world.a.user.save()
    agree(world.a)
    assert both(world.login(world.a), world, there) == [(403, "ai_off")] * 2


def test_the_package_is_loaded_only_when_it_is_used():
    """It takes over a second. Backups and the demo job start many commands, also without a key."""
    code = (
        "import sys, django; django.setup(); import sharelo.urls; "
        "assert 'ai.client' in sys.modules; "
        "sys.exit('loaded' if 'anthropic' in sys.modules else 0)"
    )
    ran = subprocess.run(
        [sys.executable, "-c", code],
        cwd=django_settings.BASE_DIR,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "sharelo.settings_test"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (ran.returncode, ran.stderr) == (0, "")
