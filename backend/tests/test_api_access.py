import datetime
import io
import uuid
from pathlib import Path

import pytest
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from importers.banks import own_names, shop_rules
from ledger.models import Category, Expense, ImportBatch, RecurringRule, SubscriptionAnswer
from ledger.services import (
    balances,
    budgets,
    expenses,
    groups,
    merchants,
    receipts,
    recurring,
    trips,
)
from pantry.models import Meal, MealRound, PlannedMeal, ReceiptReading
from tests.bank_formats_kit import make_format, stage
from tests.conftest import World
from tests.receipts_kit import photo
from tests.shared_world import shared

pytestmark = pytest.mark.django_db

FIXTURES = Path(__file__).parent / "fixtures" / "banks"

OK_STATUSES = {200, 201, 204}

# (path template, method) -> body factory, the status a guest of Rome gets by design, and the one
# signed-in member A gets (067). A's 404s are by design too: the bank rows are the guest's, and
# Rome is nobody's main group, so it has no budgets.
# Templates use {g} group, {e} expense, {r} rule, {s} settlement, {b} bank import batch,
# {w} pending bank row, {h} shop rule, {u} budget, {m} merchant memory, {f} bank format.
ROUTES = [
    ("groups/{g}/", "GET", None, 200, 200),
    ("groups/{g}/link", "POST", lambda w: {"active": False}, 401, 200),
    # 056: the type is edited by profiles only; Hide is a profile's own view.
    ("groups/{g}/", "PATCH", lambda w: {"kind": "trip"}, 401, 200),
    ("groups/{g}/hide", "POST", lambda w: {"hidden": False}, 401, 200),
    # 051: a guest session has no profile and so no main group.
    ("groups/{g}/make-main", "POST", None, 401, 200),
    # 067: {p} is Bea, who joined after A. Both need an account.
    ("groups/{g}/share-link", "POST", None, 401, 200),
    ("groups/{g}/members/{p}/end-access", "POST", None, 401, 200),
    # 076: Bea's access was not ended, so past the checks it is a 409; anybody may leave.
    ("groups/{g}/members/{p}/restore-access", "POST", None, 401, 409),
    ("groups/{g}/leave", "POST", lambda w: {"accept_open_balance": True}, 200, 200),
    ("groups/{g}/members/", "POST", lambda w: {"display_name": "Janet"}, 201, 201),
    ("groups/{g}/category-defaults/", "GET", None, 200, 200),
    ("groups/{g}/category-defaults/", "PUT", lambda w: {}, 200, 200),
    ("groups/{g}/expenses/", "GET", None, 200, 200),
    ("groups/{g}/expenses/export/", "GET", None, 200, 200),
    ("groups/{g}/expenses/", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/expenses/{e}/", "PATCH", lambda w: {"description": "x"}, 200, 200),
    ("groups/{g}/expenses/{e}/", "DELETE", None, 204, 204),
    # 073: {k} is an id made on a device; an unknown one is 204 too.
    ("groups/{g}/expenses/by-client-id/{k}/", "DELETE", None, 204, 204),
    # 070: {x} is a receipt of the expense. JSON instead of a file: past the membership check.
    ("groups/{g}/expenses/{e}/receipts/", "POST", lambda w: {}, 415, 415),
    ("groups/{g}/expenses/{e}/receipts/{x}/", "GET", None, 200, 200),
    ("groups/{g}/expenses/{e}/receipts/{x}/", "DELETE", None, 204, 204),
    # 053: an empty body is refused by the serializer, past the membership check.
    ("groups/{g}/expenses/bulk/", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/descriptions/", "GET", None, 200, 200),
    ("groups/{g}/rate/", "GET", None, 400, 400),
    ("groups/{g}/balances/", "GET", None, 200, 200),
    ("groups/{g}/summary/", "GET", None, 200, 200),
    ("groups/{g}/analytics/", "GET", None, 200, 200),
    ("groups/{g}/analytics/look-ahead/", "GET", None, 200, 200),
    ("groups/{g}/analytics/people/", "GET", None, 200, 200),
    # 400: the world's group is shorter than 60 days, which only a member is told (065).
    ("groups/{g}/analytics/year/", "GET", None, 400, 400),
    ("groups/{g}/analytics/people/export/", "GET", None, 200, 200),
    ("groups/{g}/analytics/year/export/", "GET", None, 400, 400),
    ("groups/{g}/settlements/", "GET", None, 200, 200),
    ("groups/{g}/settlements/", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/settlements/{s}/", "DELETE", None, 204, 204),
    ("groups/{g}/move-to-home", "POST", lambda w: {}, 401, 400),
    # 083: {p} is Bea, whom neither owes (400 no_debt); she owes A, so A may remind her.
    ("groups/{g}/pay/{p}/", "GET", None, 400, 400),
    ("groups/{g}/pay/{p}/paid", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/members/{p}/remind", "POST", None, 400, 200),
    ("groups/{g}/recurring/", "GET", None, 200, 200),
    ("groups/{g}/recurring/status/", "GET", None, 200, 200),
    ("groups/{g}/recurring/upcoming/", "GET", None, 200, 200),
    ("groups/{g}/recurring/", "POST", lambda w: {}, 400, 400),
    # 066: {a} is a tracked payment of Rome, {d} a dismissed one.
    ("groups/{g}/subscriptions/", "GET", None, 200, 200),
    ("groups/{g}/subscriptions/", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/subscriptions/{d}/", "DELETE", None, 204, 204),
    ("groups/{g}/subscriptions/{a}/dismiss", "POST", None, 200, 200),
    ("groups/{g}/recurring/{r}/", "PATCH", lambda w: {"description": "x"}, 200, 200),
    ("groups/{g}/recurring/{r}/", "DELETE", None, 204, 204),
    ("groups/{g}/recurring/{r}/pause", "POST", None, 200, 200),
    ("groups/{g}/recurring/{r}/resume", "POST", None, 200, 200),
    ("groups/{g}/recurring/{r}/skip", "POST", None, 200, 200),
    # JSON instead of a multipart file: past the membership check, refused by the parser.
    ("groups/{g}/bank-imports/", "POST", lambda w: {}, 415, 415),
    # {b} is a batch without rows, which any member may read (one with rows is uploader-only).
    ("groups/{g}/bank-imports/{b}/", "GET", None, 200, 200),
    # {w} is a pending bank row the guest uploaded; {h} a shop rule of the group.
    ("groups/{g}/bank-rows/", "GET", None, 200, 200),
    ("groups/{g}/bank-rows/{w}/resolve", "POST", lambda w: {"decision": "skip"}, 200, 404),
    ("groups/{g}/bank-rows/{w}/undo", "POST", None, 400, 404),
    ("groups/{g}/bank-rows/{w}/link", "POST", lambda w: {}, 400, 404),
    ("groups/{g}/bank-rows/{w}/split", "POST", None, 400, 404),
    ("groups/{g}/bank-rows/{w}/merge", "POST", None, 400, 404),
    ("groups/{g}/bank-rows/resolve-suggested", "POST", lambda w: {"all": True}, 200, 200),
    ("groups/{g}/bank-rows/resolve-chosen", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/bank-rows/drafts", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/shop-rules/", "GET", None, 200, 200),
    ("groups/{g}/shop-rules/", "POST", lambda w: {}, 400, 400),
    ("groups/{g}/shop-rules/{h}/", "PATCH", lambda w: {"match_text": "Coop"}, 200, 200),
    ("groups/{g}/shop-rules/{h}/", "DELETE", None, 204, 204),
    # Bank formats moved out of the group in 060 (NON_GROUP_ROUTES below). A guest member reads
    # the refund targets of a row it holds from before 060: none for a money-out row.
    ("groups/{g}/bank-rows/{w}/link-targets", "GET", None, 200, 404),
    # Merchant memory (030) is group data like shop rules: any member. {m} is a Rome memory.
    ("groups/{g}/merchants/", "GET", None, 200, 200),
    ("groups/{g}/merchants/{m}/", "DELETE", None, 204, 204),
    ("groups/{g}/merchants/{m}/make-rule", "POST", None, 201, 201),
    # Budgets (029) live on a main group: a guest session is past the membership check, then
    # needs a profile. {u} is a budget of Home.
    ("groups/{g}/budgets/", "GET", None, 401, 404),
    ("groups/{g}/budgets/", "POST", lambda w: {}, 401, 404),
    ("groups/{g}/budgets/status/", "GET", None, 401, 404),
    ("groups/{g}/budgets/suggestion/", "GET", None, 401, 404),
    ("groups/{g}/budgets/{u}/", "PATCH", lambda w: {"amount_cents": 1}, 401, 404),
    ("groups/{g}/budgets/{u}/", "DELETE", None, 401, 404),
    # Trip (081): a guest sees the card; dates and budgets need an account. {v} is Rome's budget.
    ("groups/{g}/trip/", "GET", None, 200, 200),
    # 082: {g} is a trip here.
    ("groups/{g}/trip/summary/", "GET", None, 200, 200),
    ("groups/{g}/trip/", "PATCH", lambda w: {"start_date": "2026-10-01"}, 401, 200),
    ("groups/{g}/trip/budgets/", "POST", lambda w: {"amount_cents": 1, "person": "me"}, 401, 201),
    ("groups/{g}/trip/budgets/{v}/", "PATCH", lambda w: {"amount_cents": 1}, 401, 200),
    ("groups/{g}/trip/budgets/{v}/", "DELETE", None, 401, 204),
    # Shopping list and pantry (093, 094): everybody in the group. Each kind of change:
    # test_shopping_access.py, test_pantry_access.py.
    ("groups/{g}/pantry/", "GET", None, 200, 200),
    # 095: {y} is a reading of Rome. Rome has no pantry here, which only a member is told.
    ("groups/{g}/expenses/{e}/receipts/{x}/read", "POST", None, 409, 409),
    ("groups/{g}/pantry/readings/", "POST", lambda w: {}, 409, 409),
    ("groups/{g}/pantry/readings/{y}/confirm", "POST", lambda w: {"put": []}, 200, 200),
    # 096: {y} is a meal and a planned meal of Rome too. Each of them: test_meals_access.py.
    ("groups/{g}/meals/", "GET", None, 200, 200),
    ("groups/{g}/meals/rounds/", "POST", lambda w: {}, 409, 409),
    ("groups/{g}/meals/rules/", "POST", lambda w: {}, 409, 409),
    ("groups/{g}/meals/plan/", "POST", lambda w: {}, 409, 409),
    ("groups/{g}/meals/plan/{y}/", "DELETE", None, 409, 409),
    ("groups/{g}/meals/{y}/", "PATCH", lambda w: {}, 409, 409),
    ("groups/{g}/meals/{y}/cooked", "POST", lambda w: {}, 409, 409),
    ("groups/{g}/shopping/", "GET", None, 200, 200),
    ("groups/{g}/shopping/suggestions/", "GET", None, 200, 200),
    ("groups/{g}/shopping/changes/", "POST", lambda w: {}, 400, 400),
    # Splitwise CSV import (035) rewrites the group's balances: a profile member only.
    ("groups/{g}/splitwise-csv/preview", "POST", lambda w: {}, 401, 415),
    ("groups/{g}/splitwise-csv/import", "POST", lambda w: {}, 401, 415),
]
ROW_IDS = [f"{m} {t}" for t, m, *_ in ROUTES]


def make_rome_ids(world) -> dict:
    rome = world.rome
    a_rome, b_rome = world.member(world.a, rome), world.member(world.b, rome)
    expense = expenses.create_expense(
        rome,
        description="Taxi",
        amount_cents=1000,
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        payers={a_rome.id: 1000},
        splits={a_rome.id: 500, b_rome.id: 500},
        split_type="equal",
    )
    raw = photo()
    receipt, _ = receipts.add_receipt(rome, expense.id, io.BytesIO(raw), len(raw), uuid.uuid4())
    rule = recurring.create_rule(
        rome,
        description="Rent",
        amount_cents=1000,
        payer=a_rome,
        split_type="equal",
        split_params={},
        category=world.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2026, 10, 1),
    )
    settlement = balances.record_settlement(rome, b_rome, a_rome, 100, datetime.date(2026, 10, 2))
    batch = ImportBatch.objects.create(group=rome, source="wise")
    # Since 060 only a profile uploads; rows a guest staged before 060 still exist, so the
    # matrix keeps them by moving A's staged rows to Gus.
    staged = stage(rome, a_rome, "revolut_review.csv").batch
    staged.bank_rows.update(uploaded_by=world.gus)
    shop_rule = shop_rules.save_rule(
        rome, world.gus, match_text="Esselunga", category=world.groceries, preset="equal"
    )
    budget = budgets.create_budget(world.home, world.groceries, 40000, world.a)
    memory = merchants.learn(
        rome,
        text="Coop 4417",
        description="Coop",
        category=world.groceries,
        preset="equal",
        params={},
    )
    paid = {"group": rome, "merchant_key": "netflix", "label": "Netflix"}
    tracked = SubscriptionAnswer.objects.create(
        **paid,
        status="tracked",
        currency="EUR",
        frequency="monthly",
        first_date=datetime.date(2026, 10, 1),
        first_cents=1199,
    )
    dismissed = SubscriptionAnswer.objects.create(
        **{**paid, "merchant_key": "gym"}, status="dismissed"
    )
    reading = ReceiptReading.objects.create(group=rome, uid=uuid.uuid4(), sha256="0" * 64)
    asked = MealRound.objects.create(group=rome, uid=reading.uid, people=2, meal="dinner", buy=0)
    idea = Meal.objects.create(
        group=rome,
        uid=reading.uid,
        round=asked,
        title="Soup",
        minutes=5,
        people=2,
        ingredients=[],
        steps=[],
    )
    PlannedMeal.objects.create(group=rome, uid=reading.uid, meal=idea, day=timezone.localdate())
    groups.set_kind(rome, "trip")
    trip_budget = trips.create_budget(rome, 50000, world.a, personal=False)
    return {
        "v": trip_budget.id,
        "p": b_rome.id,
        "a": tracked.id,
        "d": dismissed.id,
        "m": memory.id,
        "u": budget.id,
        "g": rome.id,
        "e": expense.id,
        "x": str(receipt.public_id),
        "y": str(reading.uid),
        "k": "0b8f8a52-3f0e-4a57-9d0e-6f3a2f6f1c11",
        "r": rule.id,
        "s": settlement.id,
        "b": batch.id,
        "w": staged.bank_rows.order_by("id").first().id,
        "h": shop_rule.id,
    }


@shared
def _start():
    world = World()
    return world, make_rome_ids(world)


@pytest.fixture
def world(_start):
    return _start[0]


@pytest.fixture
def rome_ids(_start):
    return _start[1]


def call(client, ids, template, method, body):
    path = "/api/" + template.format(**ids)
    return getattr(client, method.lower())(path, body, format="json")


ROLE_COLUMNS = ("template", "method", "body", "guest_status", "member_status")


@pytest.mark.parametrize(ROLE_COLUMNS, ROUTES, ids=ROW_IDS)
def test_every_group_route_gives_a_member_the_status_in_its_row(
    world, api_a, rome_ids, template, method, body, guest_status, member_status
):
    response = call(api_a, rome_ids, template, method, body(world) if body else None)
    assert response.status_code == member_status, response.content


@pytest.mark.parametrize(ROLE_COLUMNS, ROUTES, ids=ROW_IDS)
def test_every_group_route_is_404_for_outsider_and_open_to_guest_member(
    world, api_c, rome_ids, template, method, body, guest_status, member_status
):
    payload = body(world) if body else None
    missing = {**rome_ids, "g": 999999}
    gone = call(api_c, missing, template, method, payload)
    assert gone.status_code == 404

    outsider = call(api_c, rome_ids, template, method, payload)
    assert outsider.status_code == 404
    assert outsider.content == gone.content  # no existence leak, byte for byte

    anonymous = call(APIClient(), rome_ids, template, method, payload)
    assert anonymous.status_code == 404

    guest = call(world.guest_client(), rome_ids, template, method, payload)
    assert guest.status_code == guest_status, guest.content


def _routes(patterns, prefix=""):
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _routes(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            yield route, p.callback


def test_route_table_covers_every_group_url():
    covered = {(t, m) for t, m, *_ in ROUTES}
    seen = set()
    for route, callback in _routes(get_resolver().url_patterns):
        if not route.startswith("api/groups/<int:group_id>/"):
            continue
        template = (
            route.removeprefix("api/")
            .replace("<int:group_id>", "{g}")
            .replace("<int:eid>", "{e}")
            .replace("<uuid:public_id>", "{x}")
            .replace("<uuid:uid>", "{y}")
            .replace("<uuid:client_id>", "{k}")
            .replace("<int:rid>", "{r}")
            .replace("<int:mid>", "{p}")
            .replace("<int:aid>", "{a}")
            .replace("<int:did>", "{d}")
            .replace("<int:sid>", "{s}")
            .replace("<int:batch_id>", "{b}")
            .replace("<int:row_id>", "{w}")
            .replace("<int:rule_id>", "{h}")
            .replace("<int:bid>", "{u}")
            .replace("<int:tid>", "{v}")
            .replace("<int:merchant_id>", "{m}")
            .replace("<int:format_id>", "{f}")
            .replace("<int:name_id>", "{n}")
        )
        for method in ("get", "post", "put", "patch", "delete"):
            if hasattr(callback.cls, method):
                seen.add((template, method.upper()))
    assert seen - covered == set(), "routes missing from ROUTES"
    assert covered - seen == set(), "ROUTES rows with no route"


# ---- Every route outside groups/{g}/ (ticket 034) ----
# (path template, method) -> status by design for: anonymous, a guest session (holds only Gus,
# a guest member of Rome), and signed-in A. Empty JSON bodies: a 400 means "past the access
# check, refused by validation". {g} is Rome (linked into A's Home), {t} its share token.
# Profile-only routes (022 home/*, 028 verify-email/send, 033 notifications + push, creating a
# group) give the guest 401; that is the case most likely to break silently.
NON_GROUP_ROUTES = [
    ("schema/", "GET", 200, 200, 200),
    # 067: development only (DEBUG=1), tests/test_security_headers.py.
    ("docs/", "GET", 404, 404, 404),
    ("auth/register", "POST", 400, 400, 400),
    ("auth/sign-up", "POST", 400, 400, 400),
    ("auth/sign-up/confirm", "POST", 400, 400, 400),
    ("auth/login", "POST", 400, 400, 400),
    ("auth/logout", "POST", 200, 200, 200),
    ("auth/google", "POST", 400, 400, 400),
    ("auth/password-reset", "POST", 400, 400, 400),
    ("auth/password-reset/confirm", "POST", 400, 400, 400),
    ("auth/verify-email/send", "POST", 401, 401, 200),
    ("auth/verify-email/confirm", "POST", 400, 400, 400),
    ("auth/email-change/confirm", "POST", 400, 400, 400),
    ("account/email", "POST", 401, 401, 400),
    ("account/password", "POST", 401, 401, 400),
    ("account/payment-details", "GET", 401, 401, 200),
    ("account/payment-details", "PATCH", 401, 401, 400),
    ("account/export", "GET", 401, 401, 200),
    # 064: my own names and account numbers. {n} is one of A's.
    ("account/own-names/", "GET", 401, 401, 200),
    ("account/own-names/", "POST", 401, 401, 400),
    ("account/own-names/{n}/", "DELETE", 401, 401, 204),
    ("account/delete", "GET", 401, 401, 200),
    ("account/delete", "POST", 401, 401, 400),
    ("me", "GET", 200, 200, 200),
    ("about/", "GET", 200, 200, 200),  # 084: the facts of the privacy page
    # 085: only as /demo/api/demo/start.
    ("demo/start", "POST", 404, 404, 404),
    ("notifications", "GET", 401, 401, 200),
    ("notifications", "PATCH", 401, 401, 200),
    ("push/subscriptions", "POST", 401, 401, 400),
    # 095: agreeing that receipts are read by Claude.
    ("ai/consent", "POST", 401, 401, 400),
    ("ai/consent", "DELETE", 401, 401, 204),
    ("push/subscriptions", "DELETE", 401, 401, 400),
    ("groups/", "GET", 200, 200, 200),
    ("groups/", "POST", 401, 401, 400),
    ("trips/compare/", "GET", 200, 200, 200),
    ("join/{t}/", "GET", 200, 200, 200),
    ("join/{t}/", "POST", 400, 400, 400),
    ("join/{t}/claim", "POST", 400, 400, 400),
    ("categories/", "GET", 200, 200, 200),
    # 058: household categories; {c} is the default "General". Writes are profile only.
    ("categories/", "POST", 401, 401, 400),
    ("categories/{c}/", "PATCH", 401, 401, 400),
    ("categories/{c}/merge/", "GET", 401, 401, 400),
    ("categories/{c}/merge/", "POST", 401, 401, 400),
    ("home/analytics/", "GET", 401, 401, 200),
    ("home/analytics/look-ahead/", "GET", 401, 401, 200),
    ("home/analytics/people/", "GET", 401, 401, 200),
    ("home/analytics/year/", "GET", 401, 401, 200),
    ("home/expenses/", "GET", 401, 401, 200),
    ("home/expenses/export/", "GET", 401, 401, 200),
    ("home/analytics/people/export/", "GET", 401, 401, 200),
    ("home/analytics/year/export/", "GET", 401, 401, 200),
    ("home/analytics/trip/{g}/", "GET", 401, 401, 200),
    # Splitwise API import (046): profile only; signed in without a key header = 400.
    ("splitwise/groups/", "POST", 401, 401, 400),
    ("splitwise/stats/", "POST", 401, 401, 400),
    ("splitwise/preview/", "POST", 401, 401, 400),
    ("splitwise/import/", "POST", 401, 401, 400),
    # 050: remembered matches and choosable accounts; profile only, no key.
    ("splitwise/people/", "GET", 401, 401, 200),
    # 060: bank formats are the profile's own. Multipart routes refuse a JSON body (415) only
    # past the profile check; {f} is a format of A.
    ("bank-formats/", "GET", 401, 401, 200),
    ("bank-formats/", "POST", 401, 401, 415),
    ("bank-formats/sniff", "POST", 401, 401, 415),
    ("bank-formats/preview", "POST", 401, 401, 415),
    ("bank-formats/{f}/", "PATCH", 401, 401, 200),
    ("bank-formats/{f}/", "DELETE", 401, 401, 204),
    ("bank-formats/{f}/remap", "POST", 401, 401, 415),
]
NON_GROUP_IDS = [f"{m} {t}" for t, m, *_ in NON_GROUP_ROUTES]
PROFILE_ONLY = {(t, m) for t, m, anon, guest, _ in NON_GROUP_ROUTES if guest == 401}


def _non_group_call(world, client, template, method):
    general = Category.objects.get(is_default=True, name="General").id
    fmt = make_format(world.a, "wise").id if "{f}" in template else 0
    name = own_names.add_name(world.a, "Ann A").id if "{n}" in template else 0
    path = "/api/" + template.format(
        g=world.rome.id, t=world.rome.share_token, c=general, f=fmt, n=name
    )
    return getattr(client, method.lower())(path, {}, format="json")


@pytest.mark.parametrize(
    ("template", "method", "anon", "guest", "signed_in"), NON_GROUP_ROUTES, ids=NON_GROUP_IDS
)
def test_every_non_group_route_gives_anonymous_its_declared_status(
    world, template, method, anon, guest, signed_in
):
    response = _non_group_call(world, APIClient(), template, method)
    assert response.status_code == anon, response.content


@pytest.mark.parametrize(
    ("template", "method", "anon", "guest", "signed_in"), NON_GROUP_ROUTES, ids=NON_GROUP_IDS
)
def test_every_non_group_route_gives_a_guest_session_its_declared_status(
    world, template, method, anon, guest, signed_in
):
    response = _non_group_call(world, world.guest_client(), template, method)
    assert response.status_code == guest, response.content


@pytest.mark.parametrize(
    ("template", "method", "anon", "guest", "signed_in"), NON_GROUP_ROUTES, ids=NON_GROUP_IDS
)
def test_profile_only_routes_are_open_to_a_signed_in_profile(
    world, api_a, template, method, anon, guest, signed_in
):
    response = _non_group_call(world, api_a, template, method)
    assert response.status_code == signed_in, response.content
    if (template, method) in PROFILE_ONLY:
        assert response.status_code != 401  # the passing pair of the guest refusal


def test_route_table_covers_every_non_group_url():
    declared = {(t, m): rest for t, m, *rest in NON_GROUP_ROUTES}
    assert all(len(rest) == 3 and all(rest) for rest in declared.values()), (
        "every row needs an anonymous, a guest-session and a signed-in status"
    )
    seen = set()
    for route, callback in _routes(get_resolver().url_patterns):
        if not route.startswith("api/") or route.startswith("api/groups/<int:group_id>/"):
            continue
        template = (
            route.removeprefix("api/")
            .replace("<int:group_id>", "{g}")
            .replace("<str:token>", "{t}")
            .replace("<int:cid>", "{c}")
            .replace("<int:format_id>", "{f}")
            .replace("<int:name_id>", "{n}")
        )
        for method in ("get", "post", "put", "patch", "delete"):
            if hasattr(callback.cls, method):
                seen.add((template, method.upper()))
    assert seen - set(declared) == set(), "non-group routes missing from NON_GROUP_ROUTES"
    assert set(declared) - seen == set(), "NON_GROUP_ROUTES rows with no route"


def test_member_of_group_a_cannot_touch_group_b_expense_by_id(world, api_a, rome_ids):
    other = expenses.create_expense(
        world.home,
        description="Rent",
        amount_cents=100,
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        payers={world.member(world.a, world.home).id: 100},
        splits={world.member(world.a, world.home).id: 100},
        split_type="personal",
    )
    url = f"/api/groups/{rome_ids['g']}/expenses/{other.id}/"
    assert api_a.patch(url, {"description": "x"}, format="json").status_code == 404
    assert api_a.delete(url).status_code == 404
    assert Expense.objects.get(pk=other.pk).description == "Rent"
    own = f"/api/groups/{rome_ids['g']}/expenses/{rome_ids['e']}/"
    assert api_a.patch(own, {"description": "x"}, format="json").status_code == 200


def test_rule_of_another_group_is_404_for_a_member(world, api_a, rome_ids):
    a_home = world.member(world.a, world.home)
    foreign = RecurringRule.objects.get(pk=rome_ids["r"])
    assert foreign.group_id == world.rome.id
    url = f"/api/groups/{world.home.id}/recurring/{rome_ids['r']}/"
    assert api_a.patch(url, {"description": "x"}, format="json").status_code == 404
    assert a_home.group_id == world.home.id


def test_guest_of_rome_gets_404_on_home(world):
    guest = world.guest_client()
    assert guest.get(f"/api/groups/{world.home.id}/").status_code == 404
    assert guest.get(f"/api/groups/{world.rome.id}/").status_code == 200
