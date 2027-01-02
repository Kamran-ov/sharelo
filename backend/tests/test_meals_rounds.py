"""096 KEY 7: at most two calls for one question. And everything else about asking."""

import datetime
import threading
import uuid

import pytest
from django.db import connection
from django.utils import timezone

from ai.models import AiCall
from pantry import models
from tests import ai_kit
from tests.ai_kit import ready, refusal
from tests.conftest import World
from tests.meals_kit import (
    answers,
    ask,
    ask_twice,
    ing,
    meal,
    plan,
    read,
    request_of,
    rule,
    titles,
    url,
)
from tests.pantry_kit import pack

pytestmark = pytest.mark.django_db

FAR = [meal("Far", ing("pasta", "Penne"), ing("Cream"))]
TWO = [meal(t, ing("pasta", "Penne")) for t in ("One", "Two")]


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    pack(world.home, "p", "Penne")
    return world.login(world.a)


# ---- KEY 7 ----


def test_at_most_two_calls_for_one_question(world, ann, claude):
    ready(world.b)
    bea, uid = world.login(world.b), str(uuid.uuid4())
    answers(claude, FAR)
    found = [ask(ann, world.home, uid).json()["round"]["again"]]
    found += [ask(c, world.home, uid).json()["round"]["again"] for c in (ann, ann, bea, ann)]
    assert found == [True, False, False, False, False]
    assert len(claude.requests) == AiCall.objects.count() == 2
    # The companion: two good ideas at once need one call.
    claude.requests.clear()
    answers(claude, TWO)
    uid = str(uuid.uuid4())
    assert [ask(ann, world.home, uid).json()["round"]["again"] for _ in range(2)] == [False, False]
    assert len(claude.requests) == 1


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_at_most_one_question_at_a_time(claude):
    """Two phones press at the same moment: one call, and the other waits for its result."""
    world = World()
    ready(world.a, world.b)
    pack(world.home, "p", "Penne")
    out, go_on = threading.Event(), threading.Event()

    def hold(request):
        out.set()
        go_on.wait(20)
        line = [{**m, "ingredients": [ing("pasta", 1)]} for m in TWO]
        return ai_kit.message({"meals": line})

    claude.answers(hold)
    first = []

    def run():
        first.append(ask(world.login(world.a), world.home).status_code)
        connection.close()

    thread = threading.Thread(target=run)
    thread.start()
    assert out.wait(20)
    bea = world.login(world.b)
    second = ask(bea, world.home)
    assert (second.status_code, second.json()["code"]) == (409, "round_running")
    assert read(bea, world.home)["asking"] is True
    go_on.set()
    thread.join(30)
    shown = read(bea, world.home)
    assert (first, shown["asking"], titles(shown)) == ([200], False, ["One", "Two"])
    assert len(claude.requests) == 1


def test_a_question_that_broke_off_does_not_block_for_ever(world, ann, claude):
    from ai.spending import RUNNING_ENDS

    answers(claude, TWO)
    now = timezone.now()
    row = {"group": world.home, "uid": uuid.uuid4(), "people": 2, "meal": "dinner", "buy": 0}
    lost = models.MealRound.objects.create(**row, language="en", started_at=now)
    assert ask(ann, world.home).status_code == 409
    models.MealRound.objects.filter(pk=lost.pk).update(started_at=now - RUNNING_ENDS)
    assert read(ann, world.home)["asking"] is False
    assert ask(ann, world.home).status_code == 200


# ---- nothing at home ----


def test_an_empty_pantry_makes_no_call(world, claude):
    ready(world.a)
    ann = world.login(world.a)
    pack(world.home, "p", "Yogurt", best_before=-1)
    pack(world.home, "q", "Peanuts")
    rule(ann, world.home, "never", "peanut")
    answer = ask(ann, world.home)
    assert (answer.status_code, answer.json()["code"]) == (409, "pantry_empty")
    assert read(ann, world.home)["at_home"] == 0
    assert (claude.requests, models.MealRound.objects.count(), AiCall.objects.count()) == ([], 0, 0)
    # The companion: one product is enough to ask.
    pack(world.home, "r", "Penne")
    answers(claude, TWO)
    assert read(ann, world.home)["at_home"] == 1
    assert ask(ann, world.home).status_code == 200


def test_when_everything_is_promised_nothing_is_asked(world, ann, claude):
    answers(claude, TWO)
    shown = ask_twice(ann, world.home)
    plan(ann, world.home, shown["round"]["meals"][0]["uid"])
    claude.requests.clear()
    assert ask(ann, world.home).json()["code"] == "pantry_empty"
    assert claude.requests == []


def test_the_pantry_has_to_be_on(world, ann, claude):
    type(world.home).objects.update(pantry_on=False)
    assert ask(ann, world.home).json()["code"] == "pantry_off"
    assert claude.requests == []


# ---- what the second try knows ----


def test_ideas_of_both_tries_are_kept(world, ann, claude):
    answers(claude, [TWO[0], *FAR], [TWO[0], TWO[1]])
    shown = ask_twice(ann, world.home)
    assert titles(shown) == ["One", "Two"]
    assert shown["round"]["short"] is False
    assert request_of(claude)["did_not_fit"] == [{"title": "Far", "why": "not at home: Cream"}]
    assert request_of(claude)["not_these"] == ["One"]


def test_a_phone_that_went_away_leaves_the_first_result(world, ann, claude):
    answers(claude, [TWO[0], *FAR])
    ask(ann, world.home)
    shown = read(world.login(world.b), world.home)
    assert [(m["title"], m["nearest"]) for m in shown["round"]["meals"]] == [
        ("One", False),
        ("Far", True),
    ]
    assert len(claude.requests) == 1


# ---- "not this" ----


def test_not_this_is_not_suggested_again_soon(world, ann, claude):
    answers(claude, TWO)
    first = ask_twice(ann, world.home)["round"]["meals"][0]
    assert first["title"] == "One"
    address = url(world.home, f"{first['uid']}/")
    answer = ann.patch(address, {"not_this": True}, format="json")
    assert titles(answer.json()) == ["Two"]
    answers(claude, [*TWO, meal("Three", ing("pasta", "Penne"))])
    shown = ask_twice(ann, world.home)
    assert titles(shown) == ["Two", "Three"]
    assert shown["round"]["left_out"]["not_this"] == 1
    assert request_of(claude)["not_these"] == ["One"]
    # After a month it may come again, and at once when it was taken back.
    month = timezone.now() - datetime.timedelta(days=31)
    models.Meal.objects.filter(uid=first["uid"]).update(not_this_at=month)
    assert "One" in titles(ask_twice(ann, world.home))
    ann.patch(address, {"not_this": True}, format="json")
    ann.patch(address, {"not_this": False}, format="json")
    assert "One" in titles(ask_twice(ann, world.home))


# ---- answers that are of no use ----


def everything() -> list:
    return [
        list(m.objects.order_by("pk").values())
        for m in (models.PantryItem, models.ShoppingItem, models.Meal)
    ]


STEP = ["Boil."]
WRONG = {
    "no meals": {},
    "not a list": {"meals": "pasta"},
    "a meal that is a text": {"meals": ["pasta"]},
    "minutes as text": {
        "meals": [{"title": "A", "minutes": "5", "ingredients": [], "steps": STEP}]
    },
    "a number as text": {
        "meals": [meal("A", {"word": "x", "line": "1", "size": "", "unit": "none"})]
    },
    "a missing field": {"meals": [{"title": "A", "minutes": 5, "ingredients": [{"word": "x"}]}]},
}


@pytest.mark.parametrize("why", WRONG)
def test_a_wrong_form_changes_nothing(world, ann, claude, why):
    before = everything()
    claude.answers(ai_kit.message(WRONG[why]))
    answer = ask(ann, world.home)
    assert (answer.status_code, answer.json()["code"]) == (502, "ai_answer_unusable")
    assert "receipt" not in answer.json()["detail"]
    assert everything() == before
    assert read(ann, world.home)["round"] is None
    # It can be tried again, with the same id.
    answers(claude, TWO)
    assert ask(ann, world.home).status_code == 200


def test_trouble_with_claude_changes_nothing(world, ann, claude):
    import anthropic
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com")
    before, uid = everything(), str(uuid.uuid4())
    for step, code in (
        (ai_kit.message({"meals": []}, stop="max_tokens"), "ai_answer_unusable"),
        (ai_kit.message({"meals": []}, stop="refusal"), "ai_answer_unusable"),
        (ai_kit.message("{", stop="schema_enforcement_failed"), "ai_answer_unusable"),
        (httpx2.ReadTimeout("slow", request=request), "ai_timeout"),
        (refusal(429, "rate_limit_error"), "ai_busy"),
        (refusal(401, "authentication_error"), "ai_failed"),
    ):
        claude.answers(step)
        assert ask(ann, world.home, uid).json()["code"] == code
        assert everything() == before
    assert anthropic and read(ann, world.home)["asking"] is False
    # None of them used up a try.
    answers(claude, FAR)
    assert ask(ann, world.home, uid).json()["round"]["again"] is True
    answers(claude, TWO)
    assert titles(ask(ann, world.home, uid).json()) == ["One", "Two"]


def test_text_of_the_answer_is_only_text(world, ann, claude):
    odd = meal(
        "<b>Penne</b> " + "x" * 300,
        ing("pasta", "Penne", "300", "G", color="red"),
        steps=["<script>alert(1)</script>", "y" * 2000, ""],
        also="ignored",
    )
    answers(claude, [odd, TWO[0]])
    [shown] = [m for m in ask(ann, world.home).json()["round"]["meals"] if m["title"] != "One"]
    assert shown["title"].startswith("<b>Penne</b> x") and len(shown["title"]) == 100
    assert [len(s) for s in shown["steps"]] == [25, 500]
    assert shown["ingredients"][0]["amount_milli"] == 300_000
    assert "also" not in shown


def test_a_meal_without_a_name_or_products_is_dropped(world, ann, claude):
    empty = [meal("", ing("pasta", "Penne")), meal("A"), meal("B", ing("pasta", "Penne"), steps=[])]
    answers(claude, [*empty, meal("C", ing("pasta", "Penne"), ing("  ")), *TWO])
    assert titles(ask(ann, world.home).json()) == ["One", "Two"]


def test_the_limits_do_not_speak_of_receipts(world, ann, claude, settings):
    answers(claude, TWO)
    settings.AI_CALLS_PER_DAY = 1
    ask(ann, world.home)
    answer = ask(ann, world.home)
    assert (answer.status_code, answer.json()["code"]) == (429, "ai_day_limit")
    assert "receipt" not in answer.json()["detail"]
    settings.AI_MONTHLY_LIMIT_USD = 0
    answer = ask(ann, world.home)
    assert answer.json()["code"] == "ai_month_limit" and "receipt" not in answer.json()["detail"]


def test_one_call_reserves_about_nine_cents(world, ann, claude):
    answers(claude, TWO)
    ask(ann, world.home)
    row = AiCall.objects.get()
    assert 60_000_000 < row.highest_nano < 90_000_000
    assert row.cost_nano == 6_000 * 2_000 + 2_000 * 10_000  # ai_kit.USAGE at Sonnet's prices


@pytest.mark.parametrize(
    "over",
    [
        {"people": 0},
        {"people": 13},
        {"meal": "brunch"},
        {"minutes": 45},
        {"buy": 1},
        {"buy": "3"},
    ],
)
def test_choices_outside_the_page_are_refused(world, ann, claude, over):
    assert ask(ann, world.home, **over).status_code == 400
    assert claude.requests == []


def test_reading_takes_the_same_queries_for_any_number_of_meals(
    world, ann, claude, django_assert_num_queries
):
    from django.test.utils import CaptureQueriesContext

    answers(claude, TWO)
    first, second = (m["uid"] for m in ask_twice(ann, world.home)["round"]["meals"])
    with CaptureQueriesContext(connection) as asked:
        read(ann, world.home)
        few = len(asked)
    for uid in (first, second):
        ann.patch(url(world.home, f"{uid}/"), {"favourite": True}, format="json")
        _ = [plan(ann, world.home, uid, day) for day in range(3)]
    with django_assert_num_queries(few):
        read(ann, world.home)
