"""Racing writers through the API: one winner, the rest 409, never a 500 (ticket 038).

Each test commits its setup (`transaction=True`) and runs N threads, each with its own client
and its own database connection, released together by a barrier. A crash is collected as an
outcome instead of dying inside the thread.
"""

import datetime
import threading
from collections.abc import Callable

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection

from importers.banks import shop_rules
from importers.models import PendingBankRow, ShopRule
from ledger.api import views
from ledger.models import (
    Budget,
    Category,
    ImportBatch,
    Member,
    Settlement,
    SubscriptionAnswer,
)
from ledger.services import groups
from ledger.services.expenses import create_expense_from_preset
from tests.pay_kit import owes
from tests.push_stub import device
from tests.test_api_access import FIXTURES

# Two-plus threads, each its own connection, on a committed database.
pytestmark = [pytest.mark.serial, pytest.mark.django_db(transaction=True, serialized_rollback=True)]

N = 4


def race(calls: list[Callable[[], object]]) -> list:
    barrier = threading.Barrier(len(calls))
    outcomes: list = []

    def worker(call):
        try:
            barrier.wait(timeout=10)
            outcomes.append(call())
        except Exception as exc:  # surfaced in the assertion, not lost in the thread
            outcomes.append(("crashed", repr(exc)))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(c,)) for c in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return outcomes


def status_and_code(res) -> tuple[int, str | None]:
    body = res.json() if res.content else {}
    return res.status_code, body.get("code") if isinstance(body, dict) else None


def test_concurrent_budget_create_one_201_rest_409(world):
    clients = [world.login(world.a) for _ in range(N)]
    url = f"/api/groups/{world.home.id}/budgets/"
    body = {"category": world.groceries.id, "amount_cents": 40000}

    outcomes = race(
        [lambda c=c: status_and_code(c.post(url, body, format="json")) for c in clients]
    )

    assert sorted(outcomes) == [(201, None)] + [(409, "budget_exists")] * (N - 1)
    assert Budget.objects.filter(group=world.home).count() == 1


def test_two_edits_of_one_budget_at_once_both_survive(world):
    """071: amount and carry over live in one row; the second writer must not undo the first."""
    from ledger.models import BudgetLimit
    from ledger.services import budgets

    clients = [world.login(world.a) for _ in range(2)]
    for i in range(5):
        category = Category.objects.filter(parent__isnull=False).order_by("id")[i]
        made = budgets.create_budget(world.home, category, 40000, world.a)
        url = f"/api/groups/{world.home.id}/budgets/{made.id}/"
        bodies = ({"amount_cents": 50000}, {"carry_over": True})
        outcomes = race(
            [
                lambda c=c, b=b, url=url: status_and_code(c.patch(url, b, format="json"))
                for c, b in zip(clients, bodies, strict=True)
            ]
        )
        assert outcomes == [(200, None)] * 2
        row = BudgetLimit.objects.get(budget=made)
        assert (row.amount_cents, row.carry_over) == (50000, True)


def test_concurrent_shop_rule_create_one_201_rest_409(world):
    clients = [world.login(world.a) for _ in range(N)]
    url = f"/api/groups/{world.rome.id}/shop-rules/"
    body = {"match_text": "Esselunga", "category": world.groceries.id, "preset": "equal"}

    outcomes = race(
        [lambda c=c: status_and_code(c.post(url, body, format="json")) for c in clients]
    )

    assert sorted(outcomes) == [(201, None)] + [(409, "duplicate_rule")] * (N - 1)
    assert ShopRule.objects.filter(group=world.rome).count() == 1


def test_concurrent_claim_same_member_one_200_rest_409(world):
    janet = groups.add_placeholder_member(world.rome, "Janet", world.member(world.a, world.rome))
    clients = [world.guest_client() for _ in range(N)]
    for c in clients:  # fresh guest sessions: none holds a member of Rome yet
        session = c.session
        session["guest_member_ids"] = []
        session.save()
    url = f"/api/join/{world.rome.share_token}/claim"

    outcomes = race(
        [
            lambda c=c: status_and_code(c.post(url, {"member_id": janet.id}, format="json"))
            for c in clients
        ]
    )

    assert sorted(outcomes) == [(200, None)] + [(409, "member_already_claimed")] * (N - 1)
    assert Member.objects.get(pk=janet.id).guest_claimed_at is not None


def test_concurrent_stage_same_file_rows_created_once(world):
    """Not 409 by design (plan Q2, ADR 008): a racing upload must look like a re-upload.

    Each racer sends the same rows in a file that differs by trailing blank lines: byte-identical
    files are refused up front since 041 (UX only), and this race is about the rows.
    """
    from tests.bank_formats_kit import format_for

    data = (FIXTURES / "revolut_2026_09.csv").read_bytes()
    fmt = format_for(world.a, "revolut_2026_09.csv")  # 060: the uploader's own format
    clients = [world.login(world.a) for _ in range(N)]
    url = f"/api/groups/{world.rome.id}/bank-imports/"

    def upload(client, i):
        file = SimpleUploadedFile("r.csv", data + b"\n" * i, content_type="text/csv")
        return client.post(url, {"file": file, "format": fmt.id}).status_code

    outcomes = race([lambda c=c, i=i: upload(c, i) for i, c in enumerate(clients)])

    assert outcomes == [201] * N
    batches = ImportBatch.objects.filter(group=world.rome, source="bank")
    assert sorted(b.rows_created for b in batches) == [0] * (N - 1) + [7]
    assert all(b.rows_seen == 7 and b.rows_created + b.rows_skipped == 7 for b in batches)
    assert PendingBankRow.objects.filter(group=world.rome).count() == 7


def test_upsert_rule_race_updates_the_winner(world, monkeypatch):
    """Both "remember" calls miss the lookup (forced), both INSERT; the loser's IntegrityError
    turns into an update of the winner's rule: one live rule, carrying the loser's choice."""
    real_live = shop_rules._live_rule
    real_write = shop_rules._write
    first_lookup: set[int] = set()
    writes: dict[str, list] = {}

    def missed_once(group, text):
        me = threading.get_ident()
        if me not in first_lookup:
            first_lookup.add(me)
            return None
        return real_live(group, text)

    def spy_write(rule, text, category, preset, params):
        writes.setdefault(threading.current_thread().name, []).append(rule.pk)
        return real_write(rule, text, category, preset, params)

    monkeypatch.setattr(shop_rules, "_live_rule", missed_once)
    monkeypatch.setattr(shop_rules, "_write", spy_write)
    taxi = Category.objects.get(name="Taxi")
    choices = {"t0": world.groceries, "t1": taxi}
    member = world.member(world.a, world.rome)

    def remember(name):
        threading.current_thread().name = name
        rule = shop_rules.save_rule(
            world.rome,
            member,
            match_text="Esselunga",
            category=choices[name],
            preset="equal",
            upsert=True,
        )
        return rule.pk

    outcomes = race([lambda n=n: remember(n) for n in choices])

    live = list(ShopRule.objects.filter(group=world.rome))
    assert len(live) == 1
    assert outcomes == [live[0].pk, live[0].pk]
    loser = next(name for name, pks in writes.items() if len(pks) == 2)
    assert writes[loser] == [None, live[0].pk]  # failed INSERT, then UPDATE of the winner
    assert live[0].category_id == choices[loser].id


def test_concurrent_answers_to_one_suggestion_one_201_rest_409(world, monkeypatch):
    """066: tracking twice would count one subscription twice."""
    monkeypatch.setattr(views, "today", lambda: datetime.date(2026, 11, 28))
    payer = world.member(world.a, world.home)
    for month in (9, 10, 11):
        newest = create_expense_from_preset(
            world.home,
            preset="equal",
            payer_id=payer.id,
            description="Netflix",
            amount_cents=1199,
            currency="EUR",
            date=datetime.date(2026, month, 5),
            category=world.groceries,
        )
    clients = [world.login(p) for p in (world.a, world.b, world.a, world.b)]
    url = f"/api/groups/{world.home.id}/subscriptions/"
    body = {"expense": newest.id, "action": "track"}

    outcomes = race(
        [lambda c=c: status_and_code(c.post(url, body, format="json")) for c in clients]
    )
    assert sorted(outcomes) == [(201, None), *[(409, "suggestion_gone")] * (N - 1)]
    assert SubscriptionAnswer.objects.count() == 1


def test_yes_on_four_devices_at_once_records_one_settlement(world):
    """083: every device saw the same debt, so all of them send the same `after`."""
    rome = world.rome
    ann, bea = world.member(world.a, rome), world.member(world.b, rome)
    owes(rome, bea, ann, 3420)
    clients = [world.login(world.b) for _ in range(N)]
    url = f"/api/groups/{rome.id}/pay/{ann.id}/paid"
    body = {"amount_cents": 3420, "after": 0, "date": "2026-10-05"}

    outcomes = race(
        [lambda c=c: status_and_code(c.post(url, body, format="json")) for c in clients]
    )

    assert sorted(outcomes) == [(200, None)] * (N - 1) + [(201, None)]
    assert list(Settlement.objects.values_list("amount_cents", flat=True)) == [3420]


def test_two_people_remind_at_once_and_one_push_goes_out(world, push):
    rome = world.rome
    ann, bea = world.member(world.a, rome), world.member(world.b, rome)
    cyd = groups.join_group_by_token(rome.share_token, "Cyd", world.c)
    owes(rome, bea, ann, 3420)
    owes(rome, bea, cyd, 3420)
    device(world.b)
    url = f"/api/groups/{rome.id}/members/{bea.id}/remind"
    clients = [world.login(p) for p in (world.a, world.c) * 2]

    outcomes = race([lambda c=c: status_and_code(c.post(url)) for c in clients])

    assert sorted(outcomes, key=str) == [(200, None)] + [(409, "reminded_recently")] * (N - 1)
    assert len(push.calls) == 1
