"""Ticket 080: what is still to come this month, and where it will end.

World, EUR cents, Ann and Bea share Home and split everything equally. Today is 15 December 2026.

  everyday   September 80000 · October 86000 · November 79000 (Furniture 3000 + 3100 + 3000 of it)
  one-off    Sofa 90000 on 14 November
  tracked    Netflix 1799 on the 20th of September, October, November
  rule       Rent 100000 on the 1st, from December
  December   Rent 100000 (recorded) + Market 38000

Days in the basis months: 91, days left: 16. Estimate 245000 × 16 / 91 = 43076.9 → 43077; October
alone 86000 × 16 / 31 = 44387, so the range is ± 1310.
"""

import datetime

import pytest
from rest_framework.test import APIClient

from importers.banks import review
from importers.models import PendingBankRow
from ledger.api import views
from ledger.models import (
    ExchangeRate,
    Expense,
    Group,
    GroupKind,
    GroupLink,
    ImportBatch,
    Member,
    SubscriptionAnswer,
)
from ledger.services import analytics, budgets, insights, look_ahead, recurring
from ledger.services.analytics import Lens
from ledger.services.groups import create_group, join_group_by_token
from ledger.services.insights import Scope
from tests.insights_world import InsightsWorld, cat, make_profile
from tests.interleave import sweep

pytestmark = pytest.mark.django_db
D = datetime.date
TODAY = D(2026, 12, 15)


def dec(day: int) -> D:
    return D(2026, 12, day)


class House:
    """Ann and Bea with an empty Home; `worked_example` fills it."""

    def __init__(self):
        self.a, self.b = make_profile("Ann"), make_profile("Bea")
        self.home = create_group(self.a, "Home", "EUR", as_main=True)
        join_group_by_token(self.home.share_token, "Bea", profile=self.b, as_main=True)
        self.ann, self.bea = self.member(self.a), self.member(self.b)
        self.groceries, self.furniture = (
            cat("Food and drink", "Groceries"),
            cat("Home", "Furniture"),
        )
        self.rent, self.dining = cat("Home", "Rent"), cat("Food and drink", "Dining out")
        self.batches = 0

    def member(self, profile, group: Group | None = None) -> Member:
        return Member.objects.get(group=group or self.home, profile=profile)

    def spend(self, cents, day, description, *, category=None, group=None, payer=None, who=None):
        group = group or self.home
        members = who or list(group.members.order_by("id"))
        return InsightsWorld.spend(
            group,
            payer or members[0],
            cents,
            category or self.groceries,
            day,
            members,
            description,
        )

    def rule(self, description, cents, day, start, *, group=None, **extra):
        group = group or self.home
        fields = {
            "payer": group.members.order_by("id").first(),
            "split_type": "equal",
            "category": self.rent,
            "frequency": "monthly",
            **extra,
        }
        return recurring.create_rule(
            group,
            description=description,
            amount_cents=cents,
            day_of_month=day,
            start_date=start,
            **fields,
        )

    def track(self, description, cents, dates, frequency="monthly", group=None):
        """Recorded payments and the answer "track" for them."""
        made = [self.spend(cents, d, description, group=group) for d in dates]
        return SubscriptionAnswer.objects.create(
            group=group or self.home,
            merchant_key=made[0].merchant_key,
            label=description,
            status="tracked",
            currency=made[0].currency,
            frequency=frequency,
            first_date=dates[0],
            first_cents=cents,
        )

    def waiting(self, description, cents, day, uploader=None, currency="EUR") -> PendingBankRow:
        self.batches += 1
        uploader = uploader or self.ann
        return PendingBankRow.objects.create(
            group=uploader.group,
            uploaded_by=uploader,
            source="bank",
            import_batch=ImportBatch.objects.create(group=uploader.group, source="bank"),
            date=day,
            amount_cents=cents,
            currency=currency,
            description=description,
            external_id=f"bkref:1:{self.batches}",
            raw={},
        )

    def everyday(self, sofa: int = 90000) -> None:
        self.spend(1000, D(2026, 8, 20), "First")  # so September is a full month
        for cents, day, shop in (
            (40000, D(2026, 9, 5), "Market"),
            (37000, D(2026, 9, 19), "Butcher"),
            (42000, D(2026, 10, 8), "Baker"),
            (40900, D(2026, 10, 27), "Fishmonger"),
            (40000, D(2026, 11, 11), "Cheese shop"),
            (36000, D(2026, 11, 23), "Wine shop"),
        ):
            self.spend(cents, day, shop)
        for cents, day, thing in (
            (3000, D(2026, 9, 9), "Lamp"),
            (3100, D(2026, 10, 14), "Mirror"),
            (3000, D(2026, 11, 3), "Shelf"),
        ):
            self.spend(cents, day, thing, category=self.furniture)
        if sofa:
            self.spend(sofa, D(2026, 11, 14), "Sofa", category=self.furniture)

    def worked_example(self, sofa: int = 90000) -> "House":
        self.everyday(sofa)
        self.netflix = self.track("Netflix", 1799, [D(2026, m, 20) for m in (9, 10, 11)])
        self.rent_rule = self.rule("Rent", 100000, 1, dec(1))
        recurring.generate_due(dec(1))
        self.spend(38000, dec(5), "Market hall")
        return self

    def scope(self, home=True, viewer=None, **lens) -> Scope:
        return Scope(self.home, home=home, viewer=viewer or self.a, lens=Lens(**lens))

    def report(self, today=TODAY, *, home=True, viewer=None, me=None, **lens) -> dict:
        me = self.ann if me is None else me
        return look_ahead.report(self.scope(home, viewer, **lens), today, me)


@pytest.fixture
def h():
    return House()


def middle(r: dict) -> int:
    return r["expected"]["cents"] if r["expected"] else r["known_end_cents"]


def known(r: dict) -> list[tuple]:
    return [(p["label"], p["date"], p["cents"], p["state"]) for p in r["known"]["rows"]]


def client(profile) -> APIClient:
    c = APIClient()
    c.force_login(profile.user)
    return c


# ---- nothing twice ----


def test_a_recorded_rule_is_not_still_to_come_and_the_next_one_is(h):
    """KEY 1. Rent was recorded on the 1st, the gym is due on the 20th."""
    h.everyday()
    h.rule("Rent", 100000, 1, dec(1))
    h.rule("Gym", 4000, 20, dec(20))
    recurring.generate_due(dec(1))
    assert known(h.report()) == [("Gym", dec(20), 4000, "due")]

    before = h.report(dec(20))  # five in the morning: the job has not run
    assert known(before) == [("Gym", dec(20), 4000, "due")]
    recurring.generate_due(dec(20))
    after = h.report(dec(20))
    assert known(after) == []
    assert after["spent_cents"] == before["spent_cents"] + 4000
    assert middle(after) == middle(before)


def test_an_expense_with_a_future_date_is_counted_once_for_a_rule(h):
    """KEY 2a."""
    h.everyday()
    h.rule("Rent", 100000, 28, dec(28))
    before = h.report()
    assert known(before) == [("Rent", dec(28), 100000, "due")]
    h.spend(100000, dec(27), "Rent")
    after = h.report()
    assert known(after) == []
    assert (after["spent_cents"], after["dated_later_cents"]) == (100000, 100000)
    assert middle(after) == middle(before)


@pytest.mark.parametrize(("cents", "day"), [(100000, dec(19)), (151000, dec(27)), (66000, dec(27))])
def test_another_payment_of_the_same_shop_does_not_hide_the_rules_date(h, cents, day):
    """Companion of 2a: 9 days away, or more than one and a half times apart."""
    h.rule("Rent", 100000, 28, dec(28))
    h.spend(cents, day, "Rent")
    assert known(h.report()) == [("Rent", dec(28), 100000, "due")]


def test_one_expense_hides_one_date(h):
    h.rule("Rent", 100000, 28, dec(28))
    h.rule("Rent", 100000, 26, dec(26))
    h.spend(100000, dec(27), "Rent")
    assert len(known(h.report())) == 1


def test_an_expense_with_a_future_date_is_counted_once_for_a_tracked_payment(h):
    """KEY 2b. The next payment is a month after the newest one, also when that is in the future."""
    h.everyday()
    h.track("Netflix", 1799, [D(2026, m, 20) for m in (9, 10, 11)])
    before = h.report()
    assert known(before) == [("Netflix", dec(20), 1799, "due")]
    h.spend(1799, dec(20), "Netflix")
    after = h.report()
    assert known(after) == []
    assert middle(after) == middle(before)


def test_an_ordinary_expense_with_a_future_date_is_in_spent_only(h):
    h.worked_example()
    before = h.report()
    h.spend(5000, dec(28), "Concert")
    after = h.report()
    assert after["dated_later_cents"] == 5000
    assert after["spent_cents"] == before["spent_cents"] + 5000
    assert (after["known"], after["estimate"]) == (before["known"], before["estimate"])


def late_netflix(h) -> None:
    """Expected on the 1st; on the 28th without a payment it counts as stopped (066)."""
    h.everyday()
    h.track("Netflix", 1799, [D(2026, m, 1) for m in (9, 10, 11)])


def everything(h, profile, monkeypatch, today) -> list[bytes]:
    monkeypatch.setattr(views, "today", lambda: today)
    c = client(profile)
    urls = [
        f"/api/groups/{h.home.id}/analytics/look-ahead/",
        "/api/home/analytics/look-ahead/",
        f"/api/groups/{h.home.id}/recurring/upcoming/",
        f"/api/groups/{h.home.id}/budgets/status/",
    ]
    out = []
    for url in urls:
        for params in ({}, {"measure": "paid"}, {"person": "1"}) if "look" in url else ({},):
            if "person" in params:
                params = {"person": h.a.id if "home/" in url else h.ann.id}
            res = c.get(url, params)
            assert res.status_code == 200, res.content
            out.append(res.content)
    return out


def test_a_payment_waiting_in_bank_review_is_counted_once_for_its_uploader(h):
    """KEY 3a."""
    late_netflix(h)
    today = dec(28)
    without = h.report(today)
    assert known(without) == []
    row = h.waiting("Netflix", 1799, dec(2))
    for home in (True, False):
        r = h.report(today, home=home)
        assert known(r) == [("Netflix", dec(2), 1799, "in_review")]
    waiting = h.report(today)
    assert middle(waiting) == middle(without) + 1799
    review.resolve_row(row, h.ann, "shared", category=h.groceries)
    accepted = h.report(today)
    assert known(accepted) == []
    assert accepted["spent_cents"] == waiting["spent_cents"] + 1799
    assert middle(accepted) == middle(waiting)


@pytest.mark.parametrize("today", [dec(8), dec(28)], ids=["late", "stopped"])
def test_nobody_else_learns_of_a_waiting_row(h, monkeypatch, today):
    """KEY 3b: Bea's answers are the same bytes with and without Ann's row."""
    late_netflix(h)
    budgets.create_budget(h.home, h.groceries, 100, h.a, today)
    before = {p: everything(h, p, monkeypatch, today) for p in (h.a, h.b)}
    h.waiting("Netflix", 1999, dec(2))
    assert everything(h, h.b, monkeypatch, today) == before[h.b]
    assert everything(h, h.a, monkeypatch, today) != before[h.a]  # the row does something


def test_a_waiting_row_counts_with_its_own_amount(h):
    late_netflix(h)
    today = dec(8)
    row = h.waiting("Netflix", 1999, dec(2))
    mine, theirs = h.report(today), h.report(today, viewer=h.b)
    assert known(mine) == [("Netflix", dec(2), 1999, "in_review")]
    assert known(theirs) == [("Netflix", dec(1), 1799, "late")]
    review.resolve_row(row, h.ann, "shared", category=h.groceries)
    after = h.report(today)
    assert middle(after) == middle(mine)
    assert after["spent_cents"] == mine["spent_cents"] + 1999


def test_waiting_rows_of_a_weekly_payment(h):
    h.track("Cleaner", 2500, [D(2026, 11, 13), D(2026, 11, 20), D(2026, 11, 27)], "weekly")
    for day in (4, 11, 18):
        h.waiting("Cleaner", 2500, dec(day))
    assert known(h.report(dec(20))) == [
        ("Cleaner", dec(4), 2500, "in_review"),
        ("Cleaner", dec(11), 2500, "in_review"),
        ("Cleaner", dec(18), 2500, "in_review"),
        ("Cleaner", dec(25), 2500, "due"),
    ]


def test_a_waiting_row_that_repeats_a_recorded_payment_adds_nothing(h):
    h.track("Netflix", 1799, [D(2026, 10, 5), D(2026, 11, 5), dec(5)])
    before = h.report()
    h.waiting("Netflix", 1799, dec(4))  # the bank's line of the payment typed by hand
    assert h.report() == before


def test_a_foreign_waiting_row_is_converted_at_its_date(h):
    ExchangeRate.objects.create(date=dec(2), currency="USD", rate_to_eur="1.25")
    netflix = h.track("Netflix", 1799, [D(2026, 10, 1), D(2026, 11, 1)])
    Expense.objects.filter(merchant_key="netflix").update(original_currency="USD")
    SubscriptionAnswer.objects.filter(pk=netflix.pk).update(currency="USD")
    h.waiting("Netflix", 2000, dec(2), currency="USD")
    assert known(h.report()) == [("Netflix", dec(2), 1600, "in_review")]
    ExchangeRate.objects.all().delete()  # no rate: the amount recorded last
    assert known(h.report()) == [("Netflix", dec(2), 1799, "in_review")]


def test_a_hand_typed_rule_stands_for_its_tracked_payment(h):
    """066: one subscription. The rule's date is listed, the tracked one is not."""
    h.track("Netflix", 1799, [D(2026, m, 20) for m in (9, 10, 11)])
    h.rule("Netflix", 1799, 20, dec(20))
    assert known(h.report()) == [("Netflix", dec(20), 1799, "due")]


def test_a_tracked_payment_does_not_hide_a_rule_of_the_same_shop(h):
    """Two subscriptions in one shop: tracked on the 10th (in December three days late), a rule on
    the 16th. The payment of the 13th is near the rule's date and still not the rule's."""
    h.track("Phone", 1500, [D(2026, 9, 10), D(2026, 10, 10), D(2026, 11, 10), dec(13)])
    h.rule("Phone", 1500, 16, dec(16))
    assert known(h.report()) == [("Phone", dec(16), 1500, "due")]


# ---- the figures ----


def test_the_worked_example_to_the_cent(h):
    r = h.worked_example().report()
    assert r["spent_cents"] == 138000
    assert known(r) == [("Netflix", dec(20), 1799, "due")]
    assert (r["known"]["total_cents"], r["known_end_cents"]) == (1799, 139799)
    assert r["estimate"]["cents"] == 43077
    assert (r["estimate"]["months"], r["estimate"]["days_left"]) == (
        ["2026-09", "2026-10", "2026-11"],
        16,
    )
    assert r["expected"] == {"cents": 182876, "low_cents": 181566, "high_cents": 184186}
    assert r["unanswered"] == []


SCOPES = {
    "home": {},
    "group": {"home": False},
    "home ann": {"profile": "a"},
    "group bea": {"home": False, "member": "bea"},
    "paid": {"measure": "paid"},
    "personal": {"kind": "personal"},
    "shared": {"kind": "shared"},
}


def named(h, options: dict) -> dict:
    out = dict(options)
    if "profile" in out:
        out["profile"] = getattr(h, out["profile"]).id
    if "member" in out:
        out["member"] = getattr(h, out["member"]).id
    return out


def kyoto(h) -> Group:
    """A linked trip in yen with a rule due on the 21st, and a December dinner."""
    trip = create_group(h.a, "Kyoto", "JPY")
    join_group_by_token(trip.share_token, "Bea", profile=h.b)
    Group.objects.filter(pk=trip.pk).update(kind=GroupKind.TRIP)
    for day in (10, 15):
        ExchangeRate.objects.create(date=dec(day), currency="JPY", rate_to_eur=160)
    h.rule("Rail pass", 480000, 21, dec(21), group=trip)
    h.spend(100000, dec(10), "Dinner", group=trip)
    return trip


@pytest.mark.parametrize("name", SCOPES)
def test_the_three_parts_add_up_to_the_middle_of_the_range(h, name):
    h.worked_example()
    kyoto(h)
    InsightsWorld.spend(h.home, h.ann, 700, h.dining, dec(6))  # personal
    InsightsWorld.spend(h.home, h.ann, 900, h.dining, D(2026, 10, 6))
    InsightsWorld.spend(h.home, h.ann, 800, h.dining, D(2026, 8, 6))
    r = h.report(**named(h, SCOPES[name]))
    parts = (r["spent_cents"], r["known"]["total_cents"], r["estimate"]["cents"])
    assert all(isinstance(c, int) for c in parts)
    assert sum(parts) == r["expected"]["cents"] > 0
    assert r["expected"]["low_cents"] + r["expected"]["high_cents"] == 2 * r["expected"]["cents"]
    assert r["expected"]["low_cents"] >= r["known_end_cents"]
    assert r["known"]["total_cents"] == sum(p["cents"] for p in r["known"]["rows"])


@pytest.mark.parametrize("name", SCOPES)
def test_spent_is_the_insights_total(h, name):
    h.worked_example()
    kyoto(h)
    options = named(h, SCOPES[name])
    scope = h.scope(**options)
    assert h.report(**options)["spent_cents"] == insights.total(scope, dec(1), dec(31))


@pytest.mark.parametrize("measure", ["spent", "paid"])
def test_people_add_up_to_everyone(h, measure):
    h.worked_example()
    kyoto(h)
    whole = h.report(measure=measure)
    each = [h.report(measure=measure, profile=p.id) for p in (h.a, h.b)]
    assert sum(r["known_end_cents"] for r in each) == whole["known_end_cents"]
    assert ("Rail pass", dec(21), 3000, "due") in known(whole)  # 4800.00 yen at 160


def test_kinds_add_up_to_everything(h):
    h.worked_example()
    h.rule("Gym", 4000, 21, dec(21), split_type="personal")
    parts = [h.report(kind=k)["known_end_cents"] for k in ("personal", "shared")]
    assert sum(parts) == h.report()["known_end_cents"]
    assert known(h.report(kind="personal")) == [("Gym", dec(21), 4000, "due")]


def test_a_one_off_purchase_does_not_lift_the_estimate(h):
    h.worked_example()
    r = h.report()
    assert r["estimate"]["cents"] == 43077
    assert [(x["label"], x["date"], x["cents"]) for x in r["estimate"]["left_out"]] == [
        ("Sofa", D(2026, 11, 14), 90000)
    ]
    Expense.objects.get(description="Sofa").delete()
    without = h.report()
    assert without["estimate"]["cents"] == 43077
    assert without["estimate"]["left_out"] == []


def test_a_large_purchase_in_two_of_the_months_is_a_habit(h):
    h.worked_example()
    h.spend(45000, D(2026, 9, 25), "Flight")  # half the sofa
    r = h.report()
    assert r["estimate"]["left_out"] == []
    assert r["estimate"]["cents"] == insights.div_half_even((245000 + 135000) * 16, 91)


@pytest.mark.parametrize(("cents", "left_out"), [(20000, {1}), (19999, set())])
def test_one_off_starts_at_twenty_percent_of_an_average_month(cents, left_out):
    """Three months of 100000 on average, the purchase included."""
    sep, oct_, nov = (D(2026, m, 1) for m in (9, 10, 11))
    small = {n: ((sep, oct_, nov)[n % 3], 1000) for n in range(100, 100 + 280)}
    rest = 300000 - cents - 280000
    small |= {n: (nov, 1) for n in range(1000, 1000 + rest)}
    assert look_ahead.one_offs({1: (oct_, cents), **small}, 3) == left_out


def test_a_persons_estimate_leaves_out_the_same_purchases(h):
    """A chair that is a third of Bea's month but little of the household's counts for both."""
    h.worked_example()
    bea_only = InsightsWorld.spend(
        h.home, h.bea, 15000, h.furniture, D(2026, 10, 20), None, "Chair"
    )
    assert bea_only.splits.get().owed_cents == 15000
    mine = h.report(profile=h.b.id)
    assert mine["estimate"]["cents"] == insights.div_half_even((122500 + 15000) * 16, 91)
    assert [(x["label"], x["cents"]) for x in mine["estimate"]["left_out"]] == [("Sofa", 45000)]


def test_too_little_data_gives_no_estimate(h):
    h.spend(5000, D(2026, 10, 31), "First")
    for n in range(30):
        h.spend(1000, D(2026, 11, 1 + n % 28), f"Shop {chr(97 + n % 26)}{n // 26 * 'x'}")
    h.rule("Rent", 100000, 20, dec(20))
    one = h.report()
    assert (one["estimate"], one["expected"], one["usual_month_cents"]) == (None, None, None)
    assert one["known_end_cents"] == 100000
    assert h.report(D(2026, 11, 20))["estimate"] is None  # no full month at all
    Expense.objects.filter(description="First").update(date=D(2026, 9, 30))
    two = h.report()
    assert two["estimate"]["months"] == ["2026-10", "2026-11"]
    # October has nothing and still counts: 30000 over 61 days.
    assert two["estimate"]["cents"] == insights.div_half_even(30000 * 16, 61)


def test_an_empty_group_has_nothing_to_say(h):
    r = h.report()
    assert (r["spent_cents"], r["known"]["rows"], r["estimate"]) == (0, [], None)


def test_a_person_who_came_later_has_their_own_full_months(h):
    h.everyday()
    solo = InsightsWorld.spend(h.home, h.bea, 100, h.dining, dec(2))
    assert solo.id
    from ledger.models import ExpenseSplit

    # Bea has shares from October on only: November is her one full month.
    ExpenseSplit.objects.filter(member=h.bea, expense__date__lt=D(2026, 10, 1)).delete()
    assert h.report(profile=h.b.id)["estimate"] is None
    assert h.report(profile=h.a.id)["estimate"] is not None


def test_the_range_never_goes_below_spent_and_known(h):
    """Nothing in two months and 90000 in the third, spread so that it is no one-off."""
    h.spend(100, D(2026, 8, 1), "First")
    for n, shop in enumerate(("Aa", "Bb", "Cc", "Dd", "Ee", "Ff", "Gg", "Hh", "Ii", "Jj")):
        h.spend(3000, D(2026, 11, 2 * n + 1), shop)
    r = h.report()
    # All ten are at least 20 % of 10000 and alone in their month: only one-offs, estimate 0.
    assert r["estimate"]["cents"] == 0
    for n in range(40):
        h.spend(1000, D(2026, 11, 1 + n % 28), f"Shop {chr(97 + n % 26)}{chr(97 + n // 26)}x")
    r = h.report()
    assert r["estimate"]["cents"] > 0
    assert r["expected"]["low_cents"] == r["known_end_cents"]


def test_the_usual_month_is_the_middle_total(h):
    h.worked_example()
    # 81799, 87799 and, with the sofa, 170799.
    assert h.report()["usual_month_cents"] == 80000 + 7799
    Expense.objects.filter(date__lt=D(2026, 9, 1)).delete()
    # Two months, October and November: their average.
    assert h.report()["usual_month_cents"] == (87799 + 170799) // 2


# ---- what is not everyday ----


def basis(h) -> int:
    return h.report()["estimate"]["cents"]


@pytest.fixture
def plain(h):
    h.everyday(sofa=0)
    assert basis(h) == 43077
    return h


def test_payments_of_a_rule_are_not_everyday(plain):
    plain.rule("Rent", 50000, 1, D(2026, 9, 1))
    recurring.generate_due(TODAY)
    assert basis(plain) == 43077


def test_tracked_payments_are_not_everyday_also_when_they_stopped(plain):
    plain.track("Gym", 30000, [D(2026, 8, 7), D(2026, 9, 7), D(2026, 10, 7)])
    r = plain.report()
    assert (r["estimate"]["cents"], r["known"]["rows"]) == (43077, [])


def test_payments_nobody_answered_yet_are_in_neither_part_and_are_named(plain):
    for month in (9, 10, 11):
        plain.spend(30000, D(2026, month, 25), "Landlord")
    r = plain.report()
    assert r["estimate"]["cents"] == 43077
    assert r["known"]["rows"] == []
    assert r["unanswered"] == [
        {"label": "Landlord", "group_id": plain.home.id, "group_name": "Home"}
    ]
    # "Not recurring" makes them ordinary spending.
    SubscriptionAnswer.objects.create(
        group=plain.home, merchant_key="landlord", label="Landlord", status="dismissed"
    )
    r = plain.report()
    assert r["unanswered"] == []
    assert r["estimate"]["cents"] == insights.div_half_even((245000 + 90000) * 16, 91)


def linked(h, kind) -> Group:
    group = create_group(h.a, "Second", "EUR")
    join_group_by_token(group.share_token, "Bea", profile=h.b)
    Group.objects.filter(pk=group.pk).update(kind=kind)
    h.spend(9100, D(2026, 10, 12), "Odds and ends", group=group)
    return group


def test_a_trip_is_not_everyday_and_another_linked_group_is(plain):
    group = linked(plain, GroupKind.TRIP)
    assert basis(plain) == 43077
    Group.objects.filter(pk=group.pk).update(kind=GroupKind.OTHER)
    assert basis(plain) == insights.div_half_even((245000 + 9100) * 16, 91)
    # In the group's own page only the group counts.
    assert plain.report(home=False)["estimate"]["cents"] == 43077
    GroupLink.objects.filter(profile=plain.a, sub_group=group).update(active=False)
    assert basis(plain) == 43077


# ---- dates ----


def test_known_dates_of_rules(h):
    h.rule("Last day", 100, 31, D(2026, 12, 31))
    ended = h.rule("Ended", 100, 10, D(2026, 11, 10), end_date=dec(9))
    h.rule("Ends later", 100, 17, dec(17), end_date=dec(17))
    paused = h.rule("Paused", 100, 18, dec(18))
    recurring.pause_rule(paused)
    skipped = h.rule("Skipped", 100, 19, dec(19))
    recurring.skip_next(skipped)
    gone = h.rule("Deleted", 100, 20, dec(20))
    recurring.delete_rule(gone)
    h.rule("Missed", 100, 14, dec(14))  # yesterday's job did not run
    h.rule("Every year", 100, 22, dec(1), frequency="yearly", month=12)
    h.rule("Another month", 100, 22, dec(1), frequency="yearly", month=6)
    assert ended.next_date == D(2026, 11, 10)
    assert [(label, date, state) for label, date, _, state in known(h.report())] == [
        ("Missed", dec(14), "late"),
        ("Ends later", dec(17), "due"),
        ("Every year", dec(22), "due"),
        ("Last day", dec(31), "due"),
    ]


def test_a_rule_that_needs_somebody_without_access_is_not_listed(h):
    gus = join_group_by_token(h.home.share_token, "Gus")
    h.rule("By Gus", 900, 20, dec(20), payer=gus)
    h.rule("Equal", 900, 21, dec(21), payer=h.ann)
    assert len(known(h.report(home=False))) == 2
    Member.objects.filter(pk=gus.pk).update(access_ended_at=datetime.datetime.now(datetime.UTC))
    (left,) = h.report(home=False)["known"]["rows"]
    assert (left["label"], left["cents"]) == ("Equal", 900)
    assert known(h.report(home=False, member=h.ann.id))[0][2] == 450  # between the two left


def test_known_dates_of_tracked_payments(h):
    h.track("Weekly", 500, [D(2026, 11, 25), dec(2), dec(9)], "weekly")
    h.track("Yearly", 9000, [D(2024, 12, 18), D(2025, 12, 18)], "yearly")
    h.track("Late", 700, [D(2026, 10, 3), D(2026, 11, 3)])
    h.track("Stopped", 800, [D(2026, 9, 3), D(2026, 10, 3)])
    assert [(label, date, state) for label, date, _, state in known(h.report())] == [
        ("Late", dec(3), "late"),
        ("Weekly", dec(16), "due"),
        ("Yearly", dec(18), "due"),
        ("Weekly", dec(23), "due"),
        ("Weekly", dec(30), "due"),
    ]


def test_a_payment_on_the_31st_is_clamped_to_each_month(h):
    h.track("Late in the month", 700, [D(2026, 10, 31), D(2026, 11, 30), dec(31)])
    today = D(2027, 1, 30)
    found = look_ahead.upcoming(h.home, h.ann, today)
    assert [r["date"] for r in found["rows"]] == [D(2027, 1, 31), D(2027, 2, 28)]


def test_next_thirty_days_has_both_ends_and_whole_amounts(h):
    h.rule("Today", 100, 15, TODAY)
    h.rule("Last", 1000, 13, D(2027, 1, 13))
    h.rule("One too far", 10000, 14, D(2027, 1, 14))
    found = look_ahead.upcoming(h.home, h.ann, TODAY)
    assert [(r["label"], r["cents"]) for r in found["rows"]] == [("Today", 100), ("Last", 1000)]
    assert (found["total_cents"], found["to"]) == (1100, D(2027, 1, 13))


@pytest.mark.calendar_matrix
def test_first_and_last_day_of_the_month(h, calendar_today):
    today = calendar_today
    start = look_ahead.month_start(today)
    months = [start]
    for _ in range(4):
        months.insert(0, look_ahead._month_before(months[0]))
    for month in months[:4]:
        h.spend(9000, month, "Market")
        h.spend(6000, month + datetime.timedelta(days=9), "Baker")
    SubscriptionAnswer.objects.create(
        group=h.home, merchant_key="market", label="Market", status="dismissed"
    )
    SubscriptionAnswer.objects.create(
        group=h.home, merchant_key="baker", label="Baker", status="dismissed"
    )
    h.rule("Rent", 100000, 31, start)
    for day in (start, today, look_ahead.month_end(today)):
        r = h.report(day)
        left = (look_ahead.month_end(day) - day).days
        days = sum(look_ahead.month_end(m).day for m in months[1:4])
        assert r["estimate"]["days_left"] == left
        assert r["estimate"]["cents"] == insights.div_half_even(45000 * left, days)
        assert known(r) == [("Rent", look_ahead.month_end(day), 100000, "due")]
    last = h.report(look_ahead.month_end(today))
    assert last["expected"] == {"cents": 100000, "low_cents": 100000, "high_cents": 100000}


# ---- one state ----


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_a_save_between_two_reads_never_counts_twice():
    """The daily job records the rent while the card is being read."""
    h = House()
    h.everyday()

    def prepare():
        Expense.all_objects.filter(source="recurring").delete()
        from ledger.models import RecurringRule

        RecurringRule.all_objects.all().delete()
        h.rule("Rent", 100000, 15, TODAY)
        return lambda: recurring.generate_due(TODAY)

    def read():
        r = h.report()
        return r["spent_cents"], r["known"]["total_cents"]

    steps = sweep(read, prepare)
    assert [s for s in steps if s.is_mixed] == []
    assert {sum(s.during) for s in steps} == {100000}


# ---- API ----


@pytest.fixture
def api(h, monkeypatch):
    monkeypatch.setattr(views, "today", lambda: TODAY)
    h.worked_example()
    return h


def test_the_routes_give_the_report(api):
    c = client(api.a)
    group = c.get(f"/api/groups/{api.home.id}/analytics/look-ahead/").json()
    home = c.get("/api/home/analytics/look-ahead/").json()
    assert group == home
    assert (home["from"], home["to"], home["today"]) == ("2026-12-01", "2026-12-31", "2026-12-15")
    assert home["expected"]["cents"] == 182876
    assert home["known"]["rows"] == [
        {
            "key": f"tracked:{api.netflix.id}:2026-12-20",
            "label": "Netflix",
            "date": "2026-12-20",
            "cents": 1799,
            "rule_id": None,
            "tracked_id": api.netflix.id,
            "group_id": api.home.id,
            "group_name": "Home",
            "state": "due",
        }
    ]
    person = c.get("/api/home/analytics/look-ahead/", {"person": api.a.id}).json()
    assert person["known"]["total_cents"] == 900  # 1799 = 900 + 899
    assert c.get("/api/home/analytics/look-ahead/", {"person": 999999}).status_code == 400
    upcoming = c.get(f"/api/groups/{api.home.id}/recurring/upcoming/").json()
    assert [(r["label"], r["date"]) for r in upcoming["rows"]] == [
        ("Netflix", "2026-12-20"),
        ("Rent", "2027-01-01"),
    ]
    assert upcoming["total_cents"] == 101799


def test_a_missing_rate_is_said_and_not_guessed(api):
    kyoto(api)
    ExchangeRate.objects.all().delete()
    res = client(api.a).get("/api/home/analytics/look-ahead/")
    assert (res.status_code, res.json()["code"]) == (400, "no_rate")


def test_the_old_forecast_is_gone_from_every_report(api):
    c = client(api.a)
    for by in ("category", "year", "subscriptions", "month"):
        assert "projection_cents" not in c.get("/api/home/analytics/", {"by": by}).json()
    assert not hasattr(insights, "projection")
    assert analytics.EVERYONE == Lens()
