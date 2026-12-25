"""Year in review (065): one year of a group or of the viewer's Home, told in a few figures.

Nothing is calculated here that Insights also shows: every figure is read from the services behind
the Insights reports, through the same lens and over the same range, and this module only picks
from their rows. Home spreads trips into their real categories; trips have their own section.

The comparison rule: a year is compared only with a year before that is complete. When it is not,
the answer carries NO figure of that year (no total, no category change), only the reason, so no
page can turn it into a percentage. A running year is compared with the same days of last year.
"""

import datetime
from typing import Any

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Group
from ledger.services import analytics, analytics_report, home, insights, people
from ledger.services.analytics import EVERYONE, Lens
from ledger.services.insights import Scope

TOP = 5
CHANGES = 3
D = datetime.date


def _year(year: int) -> tuple[D, D]:
    return D(year, 1, 1), D(year, 12, 31)


def _year_earlier(day: D) -> D:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def _categories(scope: Scope, date_from: D, date_to: D) -> dict[Any, int]:
    if scope.home:
        return dict(
            home.home_spending_by_category(
                scope.group,
                date_from,
                date_to,
                "spread",
                viewer=scope.home_viewer,
                lens=scope.lens,
            )
        )
    return dict(analytics.spending_by_category(scope.group, date_from, date_to, lens=scope.lens))


def _months(scope: Scope, year: int) -> list[dict]:
    date_from, date_to = _year(year)
    if scope.home:
        found = home.home_spending_by_month(
            scope.group, date_from, date_to, "spread", viewer=scope.home_viewer, lens=scope.lens
        )
    else:
        found = analytics.spending_by_month(scope.group, date_from, date_to, lens=scope.lens)
    keys = [f"{year}-{month:02d}" for month in range(1, 13)]
    return [{"key": key, "cents": found.get(key, 0)} for key in keys]


def _extremes(
    months: list[dict], year: int, first: D | None, today: D
) -> tuple[dict | None, dict | None]:
    """The highest month, and the lowest FINISHED one since the first expense (an empty month in
    between counts; the running month would be "lowest" on its first day). Ties: the earlier."""
    start = first.month if first and first.year == year else 1
    end = 12 if today > D(year, 12, 31) else today.month - 1
    finished = months[start - 1 : end]
    if len(finished) < 2:
        return None, None
    highest = min(months, key=lambda m: (-m["cents"], m["key"]))
    lowest = min(finished, key=lambda m: (m["cents"], m["key"]))
    if highest["cents"] == lowest["cents"]:
        return None, None
    return highest, lowest


def _comparable(first: D | None, year: int) -> str | None:
    """Why the year before cannot be compared, from the first date with spending; None = it can."""
    if first is None or first.year >= year:
        return "first_year"
    if first > D(year - 1, 1, 31):
        return "starts_later"
    return None


def _trips(scope: Scope, date_from: D, date_to: D) -> list[dict]:
    """Insights' trip rows whose group is a trip (056): a linked shared flat is not one."""
    if not scope.home:
        return []
    lines = insights.trips(
        scope.group, date_from, date_to, viewer=scope.home_viewer, lens=scope.lens
    )
    kept = insights.trip_kind_ids([line.group_id for line in lines])
    return analytics_report.trip_rows([line for line in lines if line.group_id in kept])


def _people(scope: Scope, date_from: D, date_to: D, viewer: Profile | None) -> list[dict]:
    rows = people.people_report(
        scope.group, date_from, date_to, viewer=viewer, me=None, in_home=scope.home
    )["people"]
    if len(rows) < 2:
        return []
    who = scope.lens.profile if scope.home else scope.lens.member
    return [r for r in rows if who is None or r["person"] == who]


def year_review(
    group: Group,
    year: int | None,
    *,
    in_home: bool,
    viewer: Profile | None,
    today: D,
    person: int | None = None,
) -> dict:
    """`person` is a member id in a group and a profile id in Home, as everywhere in Insights."""
    with home.one_read_per_trip():
        return _review(group, year, in_home=in_home, viewer=viewer, today=today, person=person)


def _review(
    group: Group,
    year: int | None,
    *,
    in_home: bool,
    viewer: Profile | None,
    today: D,
    person: int | None,
) -> dict:
    if person is None:
        lens = EVERYONE
    else:
        lens = Lens(profile=person) if in_home else Lens(member=person)
    analytics_report.check_person(group, lens)
    if not in_home:
        span = insights.expense_span(group)
        if span is None or (span[1] - span[0]).days + 1 <= insights.DAY_CARD_MAX_DAYS:
            raise LedgerError(
                "year_review_too_short",
                f"the expenses of this group span at most {insights.DAY_CARD_MAX_DAYS} days",
            )
    trips = "spread" if in_home else "lines"
    scope = Scope(group, home=in_home, trips=trips, viewer=viewer, lens=lens)
    # Everyone's years, so the picker does not change with the person.
    whole = Scope(group, home=in_home, trips=trips, viewer=viewer)
    years = [int(y) for y in insights.years(whole, today)[2]]
    if year is None:
        year = years[-1] if years else today.year

    date_from, date_to = _year(year)
    running = date_from <= today <= date_to
    until = date_to
    if running:
        # Insights counts expenses dated ahead, so the date shown has to cover them.
        last = insights.last_expense_date(whole, date_from, date_to)
        until = max(today, last) if last else today

    total = insights.total(scope, date_from, date_to)
    now = _categories(scope, date_from, date_to)
    first = analytics.first_spending_date(group, lens, profiles_only=in_home)

    def label(totals: Any) -> list[dict]:
        return analytics_report._category_rows(totals, 1, {})

    compare = no_compare = None
    grew: list[dict] = []
    shrank: list[dict] = []
    reason = _comparable(first, year)
    if reason is None:
        before = D(year - 1, 1, 1), _year_earlier(until)
        before_total = insights.total(scope, *before)
        if before_total == 0:
            reason = "empty"
        else:
            compare = {
                "from": before[0],
                "to": before[1],
                "total_cents": before_total,
                "diff_cents": total - before_total,
            }
            rows, _ = analytics_report._with_compare(now, _categories(scope, *before), label)
            rows.sort(key=lambda r: (-abs(r["diff_cents"]), r["key"]))
            grew = [r for r in rows if r["diff_cents"] > 0][:CHANGES]
            shrank = [r for r in rows if r["diff_cents"] < 0][:CHANGES]
    if reason is not None:
        no_compare = {"reason": reason, "first": first}

    months = _months(scope, year)
    highest, lowest = _extremes(months, year, first, today)
    trip_rows = _trips(scope, date_from, date_to)
    shops = insights.top_merchants(
        group, date_from, date_to, profiles_only=in_home, limit=None, lens=lens
    )
    by_visits = sorted(shops, key=lambda s: (-s.count, -s.cents, s.key))
    fixed, flexible = insights.fixed_flexible(scope, date_from, date_to)
    active = None
    if running:
        report = analytics_report._subscription_report(scope, date_from, date_to, today, None)
        if report["rows"]:
            active = {"per_year_cents": report["total_cents"], "count": len(report["rows"])}
    if in_home:
        assert viewer is not None  # Scope
        biggest = home.home_top_expenses(
            group, date_from, date_to, "spread", limit=TOP, viewer=viewer, lens=lens
        )
    else:
        biggest = analytics.top_expenses(group, date_from, date_to, limit=TOP, lens=lens)

    return {
        "currency": group.currency,
        "years": years,
        "year": year,
        "from": date_from,
        "to": date_to,
        "running": running,
        "until": until,
        "total_cents": total,
        "per_month_cents": insights.per_month(total, date_from, date_to, today),
        "compare": compare,
        "no_compare": no_compare,
        "months": months,
        "highest": highest,
        "lowest": lowest,
        "categories": [r for r in label(now) if r["cents"]],
        "grew": grew,
        "shrank": shrank,
        "people": _people(scope, date_from, date_to, viewer),
        "trips": trip_rows,
        "trips_total_cents": sum(r["cents"] for r in trip_rows),
        "top_trip": max(trip_rows, key=lambda r: r["cents"])["key"] if trip_rows else None,
        "shops_by_money": analytics_report.merchant_rows(shops[:TOP]),
        "shops_by_visits": analytics_report.merchant_rows(by_visits[:TOP]),
        "fixed_cents": fixed,
        "flexible_cents": flexible,
        "subscriptions": active,
        "top_expenses": analytics_report._top_rows(biggest),
    }
