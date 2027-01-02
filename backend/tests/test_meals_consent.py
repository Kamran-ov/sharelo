"""096 KEY 6: who agreed to receipts only is asked again. And who can ask at all."""

import pytest
from django.utils import timezone

from ai.models import AiCall, AiConsent
from tests.ai_kit import agree, send_photo, switch_on
from tests.meals_kit import answers, ask, ing, meal, read
from tests.pantry_kit import pack

pytestmark = pytest.mark.django_db

TWO = [meal(t, ing("pasta", "Penne")) for t in ("One", "Two")]


@pytest.fixture
def ann(world, claude):
    switch_on(world.a)
    pack(world.home, "p", "Penne")
    answers(claude, TWO)
    return world.login(world.a)


def test_who_agreed_to_receipts_only_is_asked_again(world, ann, claude):
    AiConsent.objects.create(profile=world.a, version=1, agreed_at=timezone.now())
    assert ann.get("/api/me").json()["ai"] == {"agreed": False}
    for answer in (ask(ann, world.home), send_photo(ann, world.home)):
        assert (answer.status_code, answer.json()["code"]) == (409, "ai_consent_needed")
    assert (claude.requests, AiCall.objects.count()) == ([], 0)
    # The companion: agreed to the text that names meals.
    agree(world.a)
    assert ask(ann, world.home).status_code == 200
    assert AiCall.objects.get().purpose == "meals"


def test_only_who_was_switched_on_can_ask(world, ann, claude):
    agree(world.a)
    agree(world.b)
    type(world.rome).objects.update(pantry_on=True)
    for client, group in ((world.login(world.b), world.home), (world.guest_client(), world.rome)):
        answer = ask(client, group)
        assert (answer.status_code, answer.json()["code"]) == (403, "ai_off")
    assert claude.requests == []
    assert ask(ann, world.home).status_code == 200


def test_everybody_sees_the_result_without_a_call(world, ann, claude):
    agree(world.a)
    ask(ann, world.home)
    calls = len(claude.requests)
    for client in (world.login(world.b), ann):
        assert [m["title"] for m in read(client, world.home)["round"]["meals"]] == ["One", "Two"]
    assert len(claude.requests) == calls == 1
