"""095: what a call costs, what is counted when nobody knows, and for whom the limits are."""

import datetime

import pytest
from django.utils import timezone

from ai import prices, spending
from ai.models import AiCall
from ai.prices import Usage, cost, dollars, highest
from ledger.errors import LedgerError
from tests import limits_kit
from tests.ai_kit import message, ready, receipt, refusal, send_photo
from tests.receipts_kit import photo

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"

# ---- prices, worked out by hand ----


@pytest.mark.parametrize(
    ("model", "usage", "nano"),
    [
        # 6,000 x $0.10 and 2,000 x $0.50 per million = $0.0006 + $0.0010
        (HAIKU, Usage(input=6_000, output=2_000), 1_600_000),
        # One token is not rounded away.
        (HAIKU, Usage(input=1), 100),
        # Up to 100,000 tokens the lower prices, one more and all of them cost five times as much.
        (HAIKU, Usage(input=100_000), 10_000_000),
        (HAIKU, Usage(input=100_001), 50_000_500),
        # The cache counts for the length of the prompt: 40,000 + 30,000 + 30,001.
        (HAIKU, Usage(40_000, 30_000, 30_001, 10), 20_000_000 + 18_750_000 + 1_500_050 + 25_000),
        # $2 and $10 per million, at any length.
        (SONNET, Usage(input=6_000, output=2_000), 32_000_000),
        (SONNET, Usage(input=150_000, cache_read=10), 300_001_000),
    ],
)
def test_a_cost_is_exact(model, usage, nano):
    assert cost(model, usage) == nano and type(cost(model, usage)) is int


def test_the_highest_cost_is_never_below_a_real_one():
    """The largest answer, all pictures, and text where each byte is a token of its own."""
    for model in prices.PRICES:
        most = highest(model, pictures=5, text_bytes=90_000, max_tokens=16_000)
        prompt = 5 * prices.PICTURE_TOKENS + 90_000
        assert most >= cost(model, Usage(input=prompt, output=16_000))
        # Also when nobody expected the second list of prices.
        assert most >= cost(model, Usage(input=100_001, output=16_000))


def test_a_cost_is_shown_in_dollars_and_never_too_low():
    shown = {0: "$0.0000", 1: "$0.0001", 1_600_000: "$0.0016", 1_600_001: "$0.0017"}
    shown |= {5 * prices.NANO: "$5.0000"}
    assert {n: dollars(n) for n in shown} == shown


# ---- what stays when something goes wrong ----

pytestmark = pytest.mark.django_db


@pytest.fixture
def ann(world, claude):
    ready(world.a)
    client = world.login(world.a)
    sizes = iter(range(1000, 2000))
    # A new photo each time, or it would be read once.
    return lambda: send_photo(client, world.home, photo(900, next(sizes)))


def rows() -> list[tuple]:
    """(state, outcome, whether the highest cost counts, what it cost if not)."""
    return [
        (c.state, c.outcome, c.cost_nano == c.highest_nano, c.cost_nano)
        for c in AiCall.objects.order_by("id")
    ]


def test_an_answer_costs_what_it_used(ann):
    assert ann().status_code == 200
    assert rows() == [("done", "", False, 1_600_000)]
    call = AiCall.objects.get()
    assert (call.tokens_in, call.tokens_out, call.model) == (6_000, 2_000, HAIKU)
    assert call.cost_nano < call.highest_nano < 20_000_000  # two cents


def test_an_answer_of_no_use_costs_the_same(ann, claude):
    claude.answers(message("{", stop="max_tokens"))
    assert ann().json()["code"] == "ai_answer_unusable"
    assert rows() == [("failed", "max_tokens", False, 1_600_000)]


def test_refused_before_reading_costs_nothing(ann, claude):
    claude.answers(refusal(429, "rate_limit_error"))
    assert ann().json()["code"] == "ai_busy"
    assert rows() == [("failed", "http_429", False, 0)]


def _timeout(request):
    import httpx2

    raise httpx2.ReadTimeout("slow", request=request)


def test_a_call_with_an_unknown_end_keeps_the_highest_cost(ann, claude):
    claude.answers(_timeout)
    assert ann().json()["code"] == "ai_timeout"
    [(state, outcome, highest_counts, _)] = rows()
    assert (state, outcome, highest_counts) == ("failed", "timeout", True)


def test_three_calls_that_never_ended_do_not_block_the_fourth(world, ann):
    """A restart in the middle of calls: nobody settles them."""
    now = timezone.now()

    def lost(seconds: int) -> None:
        AiCall.objects.all().delete()
        for _ in range(3):
            AiCall.objects.create(
                purpose="receipt",
                model=HAIKU,
                highest_nano=7_000_000,
                cost_nano=7_000_000,
                created_at=now - datetime.timedelta(seconds=seconds),
            )

    lost(110)
    busy = ann()
    assert (busy.status_code, busy.json()["code"]) == (503, "ai_busy")
    assert [r[0] for r in rows()] == ["running"] * 3
    lost(121)
    assert ann().status_code == 200
    assert rows() == [
        *[("failed", "never_ended", True, 7_000_000)] * 3,
        ("done", "", False, 1_600_000),
    ]
    assert spending.spent(timezone.now()) == 3 * 7_000_000 + 1_600_000


def test_a_call_that_comes_back_after_all_has_its_real_cost(world):
    call = spending.reserve(world.a, "receipt", HAIKU, 7_000_000)
    spending._end_the_lost(timezone.now() + datetime.timedelta(seconds=121))
    assert rows() == [("failed", "never_ended", True, 7_000_000)]
    spending.settle(call, Usage(input=10))
    assert rows() == [("done", "", False, 1_000)]


# ---- the limits ----


def spend(nano: int, at: datetime.datetime | None = None, **over) -> None:
    values = {"purpose": "receipt", "model": HAIKU, "state": "done", "highest_nano": nano}
    AiCall.objects.create(**values, cost_nano=nano, created_at=at or timezone.now(), **over)


def test_the_month_is_used_up_to_the_last_nano_dollar(world, settings):
    settings.AI_MONTHLY_LIMIT_USD = 1
    spend(prices.NANO - 1_000)
    with pytest.raises(LedgerError) as refused:
        spending.reserve(world.a, "receipt", HAIKU, 1_001)
    assert refused.value.code == "ai_month_limit"
    assert spending.reserve(world.a, "receipt", HAIKU, 1_000).cost_nano == 1_000


def test_the_month_is_the_one_of_the_bill(world, settings):
    """In UTC: in Rome it is February an hour before it is at Anthropic."""
    import time_machine

    settings.AI_MONTHLY_LIMIT_USD = 1
    last = datetime.datetime(2027, 1, 31, 23, 30, tzinfo=datetime.UTC)  # 00:30 in Rome
    spend(prices.NANO, last - datetime.timedelta(days=3))
    with time_machine.travel(last, tick=False):
        with pytest.raises(LedgerError, match="again on 1 February"):
            spending.reserve(world.a, "receipt", HAIKU, 1)
    with time_machine.travel(last + datetime.timedelta(hours=1), tick=False):
        spending.reserve(world.a, "receipt", HAIKU, 1)


def _before_084(profile):
    profile.no_limits = "before_084"
    profile.save()


def _operators_gift(profile):
    profile.no_limits = "operator"
    profile.save()


def _superuser(profile):
    profile.user.is_superuser = True
    profile.user.save()


@pytest.mark.parametrize("free", [_before_084, _operators_gift, _superuser])
def test_an_account_without_limits_has_these(world, settings, free):
    from accounts.services import limits

    free(world.a)
    assert limits.exempt(world.a)

    def refused() -> str:
        with pytest.raises(LedgerError) as exc:
            spending.reserve(world.a, "receipt", HAIKU, 1_000)
        return exc.value.code

    settings.AI_MONTHLY_LIMIT_USD = 1
    spend(prices.NANO)
    assert refused() == "ai_month_limit"
    AiCall.objects.all().delete()
    settings.AI_CALLS_PER_DAY = 2
    for _ in range(2):
        spend(1, profile=world.a)
    assert refused() == "ai_day_limit"
    AiCall.objects.all().delete()
    settings.AI_CALLS_PER_DAY = 20
    for _ in range(3):
        spending.reserve(world.b, "receipt", HAIKU, 1)
    assert refused() == "ai_busy"
    # The companion: 084's limits still do not count for it.
    settings.LIMIT_EXPENSES_PER_DAY = 1
    client, body = world.login(world.a), world.expense_body(world.home, world.a)
    url = f"/api/groups/{world.home.id}/expenses/"
    assert [client.post(url, body, format="json").status_code for _ in range(3)] == [201] * 3
    assert limits_kit  # the kit of 084 is what its own tests use


def test_the_day_is_per_account_and_a_retry_does_not_count(world, ann, claude, settings):
    settings.AI_CALLS_PER_DAY = 2
    claude.answers(refusal(500, "api_error"), message(receipt()))
    assert ann().status_code == 200
    assert [(c.retry, c.state) for c in AiCall.objects.order_by("id")] == [
        (False, "failed"),
        (True, "done"),
    ]
    assert ann().status_code == 200
    third = ann()
    assert (third.status_code, third.json()["code"]) == (429, "ai_day_limit")
    assert third.json()["data"] == {"limit": 2}
    ready(world.b)
    assert send_photo(world.login(world.b), world.home, photo(700, 700)).status_code == 200


def test_old_records_go_and_this_year_stays(world):
    now = timezone.now()
    for age in (399, 401):
        spend(1, now - datetime.timedelta(days=age))
    assert spending.forget_old(now) == 1
    assert AiCall.objects.count() == 1


# ---- the settings ----


@pytest.mark.parametrize("name", ["AI_MODEL_RECEIPTS", "AI_MODEL_MEALS"])
def test_a_model_without_a_price_refuses_to_start_only_with_a_key(name):
    from sharelo.settings import check_ai_models

    check_ai_models("", {name: "claude-new-9"})
    check_ai_models("key", {name: HAIKU})
    with pytest.raises(RuntimeError, match=f"{name}='claude-new-9' has no price"):
        check_ai_models("key", {name: "claude-new-9"})


def test_the_models_of_the_settings_have_a_price(settings):
    assert (settings.AI_MODEL_RECEIPTS, settings.AI_MODEL_MEALS) == (HAIKU, SONNET)
    assert {HAIKU, SONNET} <= prices.PRICES.keys()
