import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import Profile
from ledger.management.commands import e2e_reset
from ledger.models import Category, ExchangeRate, Expense, Group, GroupLink, Member, RecurringRule
from ledger.services.recurring import job_status
from sharelo.e2e import check_e2e_settings
from tests.home_viewer import viewer_of

pytestmark = [pytest.mark.django_db, pytest.mark.calendar_matrix]  # 044 class 20

User = get_user_model()


@pytest.fixture
def e2e_on(monkeypatch, settings):
    monkeypatch.setenv("E2E", "1")
    settings.E2E = True


@pytest.fixture
def as_e2e_database(monkeypatch):
    monkeypatch.setattr(e2e_reset, "database_name", lambda: "sharelo_e2e")


@pytest.fixture
def precious_user(db):
    return User.objects.create_user("keep@example.com", "keep@example.com", "x-y-z-123456")


def test_e2e_reset_refuses_without_e2e_flag(as_e2e_database, precious_user):
    with pytest.raises(CommandError, match="E2E=1"):
        call_command("e2e_reset")
    assert User.objects.filter(username="keep@example.com").exists()


def test_e2e_reset_refuses_when_database_name_does_not_end_in_e2e(e2e_on, precious_user):
    with pytest.raises(CommandError, match="_e2e"):
        call_command("e2e_reset")
    assert User.objects.filter(username="keep@example.com").exists()


def test_e2e_reset_wipes_and_seeds_fixture_on_e2e_database(e2e_on, as_e2e_database, precious_user):
    categories = Category.objects.count()
    ExchangeRate.objects.create(date="2026-10-01", currency="USD", rate_to_eur="1.1")
    ExchangeRate.objects.create(date="2026-10-01", currency="GBP", rate_to_eur="0.85")
    call_command("e2e_reset")
    assert not User.objects.filter(username="keep@example.com").exists()
    alice = Profile.objects.get(user__email="a@example.com")
    assert Profile.objects.count() == 2 and Group.objects.count() == 2
    assert alice.main_group.name == "Home"
    assert alice.user.check_password("password1234")
    assert set(alice.main_group.members.values_list("display_name", flat=True)) == {"Alice", "Bea"}
    rome = Group.objects.get(share_token="e2e-rome-token")
    assert list(Member.objects.filter(group=rome).values_list("display_name", flat=True)) == ["Bea"]
    assert GroupLink.objects.filter(sub_group=rome).count() == 1
    assert Category.objects.count() == categories
    # Reference data survives the wipe: the old USD row stays, today's is added, GBP is removed.
    assert ExchangeRate.objects.filter(currency="GBP").count() == 0
    assert ExchangeRate.objects.filter(currency="USD").count() == 2
    default = alice.main_group.category_defaults.get()
    assert (default.category.name, default.split_type) == ("General", "equal")


def test_e2e_reset_with_recurring_run_creates_one_expense_and_moves_next_date(
    e2e_on, as_e2e_database
):
    call_command("e2e_reset", "--with-recurring-run")
    rule = RecurringRule.objects.get()
    expense = Expense.objects.get()
    assert (rule.description, rule.amount_cents) == ("Rent", 95000)
    assert rule.next_date == datetime.date(2026, 2, 1)
    assert (expense.amount_cents, expense.date) == (95000, datetime.date(2026, 1, 1))
    assert expense.recurring_rule_id == rule.id
    assert job_status("run_daily") == datetime.datetime(2026, 1, 15, 7, 13, tzinfo=datetime.UTC)


def test_e2e_reset_without_the_flag_seeds_no_rule(e2e_on, as_e2e_database):
    call_command("e2e_reset")
    assert RecurringRule.objects.count() == 0 and job_status("run_daily") is None


def test_e2e_reset_twice_gives_same_fixture(e2e_on, as_e2e_database):
    call_command("e2e_reset")
    call_command("e2e_reset")
    assert ExchangeRate.objects.filter(currency="USD").count() == 1
    assert Profile.objects.count() == 2
    assert Group.objects.get(share_token="e2e-rome-token").name == "Rome trip"
    assert Group.objects.get(name="Home").id == 1


def test_e2e_settings_refuse_foreign_allowed_hosts():
    with pytest.raises(ImproperlyConfigured, match="allows only"):
        check_e2e_settings("sharelo_e2e", "example.com")
    with pytest.raises(ImproperlyConfigured, match="_e2e"):
        check_e2e_settings("sharelo", None)
    check_e2e_settings("sharelo_e2e", "localhost,127.0.0.1")
    check_e2e_settings("sharelo_e2e", None)


def test_e2e_reset_with_insights_seeds_the_insights_figures(e2e_on, as_e2e_database):
    import datetime

    from ledger.models import Group
    from ledger.services import insights

    call_command("e2e_reset", "--with-insights")
    home = Group.objects.get(name="Home")
    scope = insights.Scope(home, home=True, viewer=viewer_of(home))
    nov = (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
    assert insights.total(scope, *nov) == 167280
    assert insights.fixed_flexible(scope, *nov) == (95000, 72280)
    rome = insights.trips(
        home, datetime.date(2026, 1, 1), datetime.date(2026, 12, 31), viewer=viewer_of(home)
    )
    assert [(t.name, t.cents, t.days, t.per_day_cents) for t in rome] == [
        ("Rome trip", 162000, 5, 32400)
    ]


def test_e2e_reset_with_subscriptions_seeds_rules_and_shops(e2e_on, as_e2e_database):
    from django.utils import timezone

    from ledger.models import Group
    from ledger.services import insights, subscriptions

    call_command("e2e_reset", "--with-subscriptions")
    home = Group.objects.get(name="Home")
    today = timezone.localdate()
    found = subscriptions.subscriptions(
        insights.Scope(home, home=True, viewer=viewer_of(home)), today
    )
    assert [(s.description, s.cents) for s in found] == [
        ("Rent", 570000),
        ("Insurance", 12000),
        ("Netflix", 10794),
    ]
    month = (today.replace(day=1), today)
    shops = insights.top_merchants(home, *month, profiles_only=True)
    assert [(m.key, m.label, m.cents, m.count) for m in shops] == [
        ("esselunga", "Esselunga", 10000, 2),
        ("bar mario", "Bar Mario", 1500, 1),
    ]


def test_e2e_reset_with_search_seeds_the_2025_esselunga_rows(e2e_on, as_e2e_database):
    import datetime

    from ledger.models import Expense, Group
    from ledger.services import search

    call_command("e2e_reset", "--with-search")
    home = Group.objects.get(name="Home")
    found = search.filter_expenses(
        Expense.objects.filter(group=home),
        search.ExpenseFilters(
            q=("esselunga",),
            date_from=datetime.date(2025, 1, 1),
            date_to=datetime.date(2025, 12, 31),
        ),
    )
    assert sorted(found.values_list("amount_cents", flat=True)) == [1800, 4000, 6000]
    cafe = search.filter_expenses(Expense.objects.all(), search.ExpenseFilters(q=("cafe",)))
    assert list(cafe.values_list("description", flat=True)) == ["Café Rossi"]


def test_e2e_reset_with_budgets_carries_fifty_euros(e2e_on, as_e2e_database):
    from django.utils import timezone

    from accounts.models import Profile
    from ledger.models import Group
    from ledger.services.budgets import budget_status

    call_command("e2e_reset", "--with-budgets")
    alice = Profile.objects.get(user__email="a@example.com")
    home = Group.objects.get(name="Home")
    (row,) = budget_status(home, timezone.localdate().replace(day=1), viewer=alice)
    assert (row.carried_cents, row.available_cents, row.spent_cents) == (5000, 45000, 0)


@pytest.mark.calendar_matrix
def test_e2e_reset_with_look_ahead_says_the_same_whatever_today_is(e2e_on, as_e2e_database):
    """080: the specs read these rows, so they must be there on the 1st and on the last day."""
    from django.utils import timezone

    from accounts.models import Profile
    from ledger.models import Group
    from ledger.services import look_ahead
    from ledger.services.insights import Scope

    call_command("e2e_reset", "--with-look-ahead")
    alice = Profile.objects.get(user__email="a@example.com")
    home = Group.objects.get(name="Home")
    found = look_ahead.report(Scope(home, home=True, viewer=alice), timezone.localdate(), None)
    rows = {r["label"]: (r["cents"], r["state"]) for r in found["known"]["rows"]}
    assert rows["Spotify"] == (1499, "in_review")
    assert rows["Netflix"][0] == 1799
    assert [r["label"] for r in found["estimate"]["left_out"]] == ["Sofa"]
    assert [r["label"] for r in found["unanswered"]] == ["Landlord"]


@pytest.mark.calendar_matrix
def test_e2e_reset_with_trip_says_the_same_whatever_today_is(e2e_on, as_e2e_database):
    """081: the specs and the screenshots read these figures."""
    from django.utils import timezone

    from ledger.models import Group, Member
    from ledger.services import trips

    call_command("e2e_reset", "--with-trip")
    today = timezone.localdate()

    def card(name):
        group = Group.objects.get(name=name)
        me = Member.objects.get(group=group, display_name="Alice")
        found = trips.report(group, me)["views"]
        return found and next(d for d in found[0]["days"] if d["date"] == today)

    bali = card("Bali")
    assert (bali["can_spend_cents"], bali["plan_diff_cents"]) == (3000, -1200)
    assert bali["local"] == {"currency": "USD", "cents": 3300}
    assert (card("Lisbon")["state"], card("Lisbon")["over_cents"]) == ("over_budget", 3000)
    assert (card("Oslo")["state"], card("Oslo")["average_cents"]) == (None, 5300)
    assert (card("Paris")["phase"], card("Paris")["days_to_go"]) == ("before", 12)
    assert card("Plain") == []


@pytest.mark.calendar_matrix
def test_e2e_reset_with_finished_trip_says_the_same_whatever_today_is(e2e_on, as_e2e_database):
    """082: the specs and the screenshots read these figures."""
    from django.utils import timezone

    from accounts.models import Profile
    from ledger.models import Group, Member
    from ledger.services import trip_summary

    call_command("e2e_reset", "--with-finished-trip")
    today = timezone.localdate()
    rome = Group.objects.get(name="Bea and Alice in Rome")
    found = trip_summary.report(rome, Member.objects.get(group=rome, display_name="Alice"))
    assert (found["total_cents"], found["days"], found["people_count"]) == (101100, 10, 3)
    assert found["per_person_day_cents"] == 3370
    assert [r["label"] for r in found["top_expenses"]] == [
        "Flight",
        "Hotel",
        "Dinner with Carla",
        "Gift 50.00 for Bea",
        "Boat for Bea",
    ]
    alice = Profile.objects.get(user__email="a@example.com")
    rows = {t["name"]: t for t in trip_summary.compare(alice, [])["trips"]}
    done = {name for name, t in rows.items() if t["finished_from"] and t["finished_from"] <= today}
    assert done == {"Bea and Alice in Rome", "New York", "Old weekend"}
    assert rows["New York"]["converted"]["total_cents"] == 40000
    assert "Bali" in rows


def test_e2e_reset_with_solo_seeds_a_profile_without_groups(e2e_on, as_e2e_database):
    from accounts.models import Profile
    from ledger.models import Member

    call_command("e2e_reset", "--with-solo")
    sol = Profile.objects.get(user__email="solo@example.com")
    assert sol.main_group_id is None
    assert not Member.objects.filter(profile=sol).exists()


def test_e2e_reset_with_group_list_seeds_every_section(e2e_on, as_e2e_database):
    """056: the groups-list e2e reads these sections for Alice (and Bea sees Oslo, not hidden)."""
    from django.utils import timezone

    from accounts.models import Profile
    from ledger.services import group_list

    call_command("e2e_reset", "--with-group-list")
    alice = Profile.objects.get(user__email="a@example.com")
    bea = Profile.objects.get(user__email="b@example.com")
    rows = {r.group.name: r for r in group_list.list_rows(alice, [], timezone.localdate())}
    by_section: dict[str, list[str]] = {}
    for name, r in rows.items():
        by_section.setdefault(r.section, []).append(name)
    assert by_section["main"] == ["Home"]
    assert by_section["active"] == ["Lisbon"]
    assert sorted(by_section["settled"]) == sorted(n for n, _ in e2e_reset.GROUP_LIST_SETTLED)
    assert by_section["hidden"] == ["Oslo"]
    assert {r.group.kind for n, r in rows.items() if n != "Home"} == {"trip"}
    bea_rows = {r.group.name: r for r in group_list.list_rows(bea, [], timezone.localdate())}
    assert bea_rows["Oslo"].section == "settled"


def test_e2e_reset_with_long_text_seeds_every_card(e2e_on, as_e2e_database):
    """044 class 32: the 390 px design spec reads these rows."""
    from importers.models import PendingBankRow
    from ledger.models import Budget

    call_command("e2e_reset", "--with-long-text")
    home = Group.objects.get(name="Home")
    shop = e2e_reset.LONG_SHOP
    assert len(shop) == 60 and " " not in shop
    expense = Expense.objects.get(group=home, description=shop)
    assert expense.amount_cents == 1234567
    category = e2e_reset.longest_category()
    assert expense.category == category
    leaves = Category.objects.filter(parent__isnull=False).select_related("parent")
    labels = [len(c.parent.name) + len(c.name) for c in leaves]
    assert len(category.parent.name) + len(category.name) == max(labels)
    assert RecurringRule.objects.get(group=home, description=shop).amount_cents == 1234567
    assert Budget.objects.get(group=home, category=category)
    assert PendingBankRow.objects.get(group=home, description=shop).amount_cents == 1234567


def test_e2e_reset_with_split_payments_seeds_the_format_and_rates(e2e_on, as_e2e_database):
    import datetime

    from importers.models import BankFormat
    from ledger.models import ExchangeRate

    call_command("e2e_reset", "--with-split-payments")
    fmt = BankFormat.objects.get(owner__user__username="a@example.com", name="Wise split")
    assert fmt.mapping["shop_amount_column"] == "target amount (after fees)"
    assert "merge_parts" not in fmt.mapping  # merge on
    assert ExchangeRate.objects.filter(currency="VND", date=datetime.date(2026, 11, 5)).exists()
    call_command("e2e_reset", "--with-split-payments")  # twice gives the same fixture
    assert BankFormat.objects.filter(name="Wise split").count() == 1


def test_e2e_reset_with_year_review_seeds_the_review(e2e_on, as_e2e_database):
    import datetime

    from django.utils import timezone

    from ledger.models import Expense, Group
    from ledger.services.year_review import year_review

    call_command("e2e_reset", "--with-year-review", "--many-expenses", "160")
    home = Group.objects.get(name="Home")
    got = year_review(home, 2023, in_home=True, viewer=viewer_of(home), today=timezone.localdate())
    assert got["no_compare"] == {"reason": "first_year", "first": datetime.date(2023, 3, 14)}
    assert got["total_cents"] == 10 * 21000 + sum(range(3, 13)) + 14500
    assert Expense.objects.filter(group=home, description__startswith="Shop").count() == 80
    foreign = Expense.objects.filter(currency__in=["JPY", "SEK"])
    assert foreign.values("group").distinct().count() == 2


def test_e2e_reset_with_found_payments_seeds_each_case(e2e_on, as_e2e_database):
    from django.utils import timezone

    from ledger.models import Group
    from ledger.services import tracked

    call_command("e2e_reset", "--with-found-payments")
    home, today = Group.objects.get(name="Home"), timezone.localdate()
    got = tracked.report(home, [], today)
    assert [(s["label"], s["frequency"], s["reason"]) for s in got["suggestions"]] == [
        ("Cleaner", "weekly", "weekly"),
        ("Gym", "monthly", "bank"),
        ("Insurance", "yearly", ""),
        ("Hosting", "monthly", "foreign"),
        ("Netflix", "monthly", ""),
    ]
    assert [(t["label"], t["stopped"], t["price_change"] is None) for t in got["tracked"]] == [
        ("Spotify", False, False),
        ("Magazine", True, True),
    ]
    call_command("e2e_reset", "--tracked-payments", "10")
    assert len(tracked.report(Group.objects.get(name="Home"), [], today)["tracked"]) == 10


def test_e2e_reset_with_operator_makes_a_full_day_and_an_unconfirmed_account(
    e2e_on, as_e2e_database, settings
):
    """084: what the specs and the screenshots start from."""
    from accounts.models import Profile
    from accounts.services import limits
    from accounts.services.access import is_confirmed
    from ledger.errors import LedgerError

    settings.EMAIL_ENABLED = True
    settings.LIMIT_EXPENSES_PER_DAY = 7
    call_command("e2e_reset", "--with-operator")
    people = {p.display_name: p for p in Profile.objects.select_related("user")}
    assert people["Olga"].user.is_superuser
    with pytest.raises(LedgerError, match="limit_expenses"):
        limits.check_expenses(limits.whom(people["Nora"].main_group, people["Nora"]))
    assert not is_confirmed(people["Uma"])
    assert is_confirmed(people["Alice"]) and limits.exempt(people["Alice"])


def test_e2e_reset_with_payment_details_makes_both_debts(e2e_on, as_e2e_database):
    """083: what the specs and the screenshots start from."""
    from accounts.models import Profile
    from accounts.services import payment_details
    from ledger.models import Group, Member
    from ledger.services import pay

    call_command("e2e_reset", "--with-payment-details")

    def owed(name, debtor, creditor):
        group = Group.objects.get(name=name)
        who = {m.display_name: m for m in Member.objects.filter(group=group)}
        return pay.owed(group, who[debtor], who[creditor].id)

    assert owed("Home", "Alice", "Bea") == 3420
    assert owed("Weekend", "Bea", "Alice") == 1200
    bea = Profile.objects.get(user__email="b@example.com")
    assert payment_details.read(bea)["iban"] == "NL91ABNA0417164300"
