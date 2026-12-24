"""Analytics as API rows: the numbers of `analytics` and `home`, labelled and ordered.

No money arithmetic happens here beyond summing rows: every figure comes from `analytics`,
`home` or `insights` (ticket 027: comparison, fixed/flexible, projection, years, trips), so a
report and the service it calls always agree to the cent.
Every key is a string so one row shape fits members, categories, trip lines and months.
"""

import calendar
import datetime
from collections.abc import Iterable, Mapping
from typing import Any

from django.utils import timezone

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Category, Group, Member
from ledger.services import analytics, home, insights, subscriptions
from ledger.services.analytics import EVERYONE, Lens
from ledger.services.insights import Scope

BY = (
    "member",
    "category",
    "month",
    "member_category",
    "fixed_flexible",
    "year",
    "top_expenses",
    "subscriptions",
    "top_merchants",
    "day",
)
HOME_BY = (
    "member",
    "category",
    "month",
    "fixed_flexible",
    "year",
    "trip",
    "top_expenses",
    "subscriptions",
    "top_merchants",
)
TRIP_BY = ("member_category", "category", "top_expenses")
CHANGES = 3
TALLEST = 3
MAX_YEARS = 5

Row = dict[str, Any]


def default_range(today: datetime.date) -> tuple[datetime.date, datetime.date]:
    last = calendar.monthrange(today.year, today.month)[1]
    return today.replace(day=1), today.replace(day=last)


def _add_years(day: datetime.date, years: int) -> datetime.date | None:
    """None when the result is past the calendar (038): no date can reach it."""
    year = day.year + years
    if year > datetime.MAXYEAR:
        return None
    try:
        return day.replace(year=year)
    except ValueError:  # 29 Feb into a non-leap year
        return day.replace(year=year, day=28)


def check_range(date_from: datetime.date, date_to: datetime.date) -> None:
    if date_from > date_to:
        raise LedgerError("invalid_range", f"from {date_from} is after to {date_to}")
    limit = _add_years(date_from, MAX_YEARS)
    if limit is not None and date_to >= limit:
        raise LedgerError("range_too_long", f"at most {MAX_YEARS} years")


def _check_by(by: str, allowed: tuple[str, ...]) -> None:
    if by not in allowed:
        raise LedgerError("invalid_by", f"by={by!r}; one of {', '.join(allowed)}")


def check_person(group: Group, lens: Lens) -> None:
    """The lens names a member of this group, or (Home) a profile of this main group. Anyone
    else gets one answer, whether or not the id exists elsewhere (063)."""
    if lens.member is None and lens.profile is None:
        return
    members = Member.objects.filter(group=group)
    if lens.member is not None:
        members = members.filter(pk=lens.member)
    else:
        members = members.filter(profile_id=lens.profile)
    if not members.exists():
        raise LedgerError("invalid_member", "person: not someone counted here")


def _member_names(ids: Iterable[int]) -> dict[int, str]:
    return dict(Member.objects.filter(pk__in=list(ids)).values_list("id", "display_name"))


def _category_names(ids: Iterable[int], level: int, short: bool = False) -> dict[int, str]:
    rows = Category.objects.filter(pk__in=list(ids)).select_related("parent")
    if level == 1 or short:
        return {c.id: c.name for c in rows}
    return {c.id: f"{c.parent.name} › {c.name}" if c.parent else c.name for c in rows}


def _by_cents(rows: list[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: (-r["cents"], r["key"]))


def _member_rows(totals: Mapping[int, int]) -> list[Row]:
    names = _member_names(totals)
    return [{"key": str(m), "label": names[m], "cents": totals[m]} for m in sorted(totals)]


def _category_rows(
    totals: Mapping[Any, int], level: int, trip_names: Mapping[int, str], short: bool = False
) -> list[Row]:
    names = _category_names((k for k in totals if isinstance(k, int)), level, short)
    rows = []
    for key, cents in totals.items():
        if isinstance(key, tuple):  # ("trip", group_id): a trip line in Home `lines` mode
            rows.append({"key": f"trip:{key[1]}", "label": trip_names[key[1]], "cents": cents})
        else:
            rows.append({"key": str(key), "label": names[key], "cents": cents})
    return _by_cents(rows)


def _month_rows(totals: Mapping[str, int]) -> list[Row]:
    return [{"key": m, "label": m, "cents": totals[m]} for m in sorted(totals)]


def _nested_rows(totals: Mapping[int, Mapping[int, int]], level: int) -> list[Row]:
    members = _member_names(totals)
    categories = _category_names({c for inner in totals.values() for c in inner}, level)
    rows = []
    for member_id in sorted(totals):
        inner = _by_cents(
            [
                {"key": str(c), "label": categories[c], "cents": cents}
                for c, cents in totals[member_id].items()
            ]
        )
        rows.append(
            {
                "key": str(member_id),
                "label": members[member_id],
                "cents": sum(r["cents"] for r in inner),
                "rows": inner,
            }
        )
    return rows


def check_category(category: int | None) -> None:
    """`category` filters by a level-1 (parent) category; a child or unknown id is refused."""
    if category is None:
        return
    if not Category.objects.filter(pk=category, parent__isnull=True).exists():
        raise LedgerError("invalid_category", f"category={category}: not a top-level category")


def _row_key(key: Any) -> str:
    return f"trip:{key[1]}" if isinstance(key, tuple) else str(key)


def _with_compare(
    rows_now: Mapping[Any, int],
    rows_then: Mapping[Any, int],
    label: Any,
) -> tuple[list[Row], list[Row]]:
    """Rows of both periods with `compare_cents`/`diff_cents`, and the top changes by |diff|."""
    changes = insights.differences(rows_now, rows_then)
    labelled = {r["key"]: r for r in label({k: c.cents for k, c in changes.items()})}
    rows = []
    for key, change in changes.items():
        row = dict(labelled[_row_key(key)])
        row["compare_cents"] = change.compare_cents
        row["diff_cents"] = change.diff_cents
        rows.append(row)
    rows = _by_cents(rows)
    moved = [r for r in rows if r["diff_cents"] != 0]
    top = sorted(moved, key=lambda r: (-abs(r["diff_cents"]), r["key"]))[:CHANGES]
    return rows, top


def _report(
    group: Group,
    date_from: datetime.date | None,
    date_to: datetime.date | None,
    rows: list[Row],
    today: datetime.date | None = None,
    *,
    totals: bool = True,
    **extra: Any,
) -> dict:
    report: dict[str, Any] = {
        "currency": group.currency,
        "from": date_from,
        "to": date_to,
        "rows": rows,
    }
    if totals:
        total = sum(r["cents"] for r in rows)
        report["total_cents"] = total
        if today is not None:
            report["projection_cents"] = insights.projection(total, date_from, date_to, today)
            report["per_month_cents"] = insights.per_month(total, date_from, date_to, today)
    report.update(extra)
    return report


def _fixed_flexible_rows(fixed: int, flexible: int) -> list[Row]:
    return [
        {"key": "fixed", "label": "Fixed", "cents": fixed},
        {"key": "flexible", "label": "Flexible", "cents": flexible},
    ]


def _top_rows(found: list[analytics.TopExpense]) -> list[Row]:
    return [
        {
            "key": f"expense:{e.expense_id}",
            "label": e.description,
            "cents": e.cents,
            "date": e.date,
            "category": e.category,
        }
        for e in found
    ]


def _year_report(scope: Scope, today: datetime.date) -> dict:
    date_from, date_to, totals = insights.years(scope, today)
    rows = [{"key": y, "label": y, "cents": c} for y, c in totals.items()]
    this_year = datetime.date(today.year, 1, 1), datetime.date(today.year, 12, 31)
    report = _report(scope.group, date_from, date_to, rows)
    report["projection_cents"] = insights.projection(
        totals.get(str(today.year), 0), *this_year, today
    )
    report["per_month_cents"] = insights.per_month(
        totals.get(str(today.year), 0), *this_year, today
    )
    return report


def _day_report(group: Group, compare: str | None, category: int | None, lens: Lens) -> dict:
    """The whole span of the group, whatever the period (like by=year); rows only when it
    spans at most `insights.DAY_CARD_MAX_DAYS` days."""
    _no_compare(compare)
    if category is not None:
        raise LedgerError("invalid_category", "by=day takes no category")
    span = insights.days(group, lens)
    rows = [{"key": d.isoformat(), "label": d.isoformat(), "cents": c} for d, c in span.rows]
    spent = [r for r in rows if r["cents"] != 0]
    tallest = sorted(spent, key=lambda r: (-r["cents"], r["key"]))[:TALLEST]
    return _report(
        group,
        span.first,
        span.last,
        rows,
        totals=False,
        total_cents=span.total_cents,
        days=span.days,
        per_day_cents=span.per_day_cents,
        tallest=[r["key"] for r in tallest],
    )


def _subscription_report(
    scope: Scope,
    date_from: datetime.date,
    date_to: datetime.date,
    today: datetime.date,
    category: int | None,
) -> dict:
    """Per year from today's active rules and tracked payments (066); the period is echoed, it
    does not change a figure."""
    if category is not None:
        raise LedgerError("invalid_category", "category is not offered for by=subscriptions")
    rows = [
        {
            **(
                {"key": f"rule:{line.rule_id}", "rule_id": line.rule_id}
                if line.rule_id is not None
                else {"key": f"tracked:{line.tracked_id}", "tracked_id": line.tracked_id}
            ),
            "label": line.description,
            "cents": line.cents,
            "group_id": line.group_id,
            "group_name": line.group_name,
            "frequency": line.frequency,
        }
        for line in subscriptions.subscriptions(scope, today)
    ]
    report = _report(scope.group, date_from, date_to, rows)
    report["projection_cents"] = None
    report["per_month_cents"] = insights.div_half_even(report["total_cents"], 12)
    return report


def merchant_rows(lines: list[insights.MerchantLine]) -> list[Row]:
    return [
        {
            "key": f"merchant:{line.key}",
            "label": line.label,
            "cents": line.cents,
            "count": line.count,
            "merchant": line.key,
        }
        for line in lines
    ]


def trip_rows(lines: list[insights.TripLine]) -> list[Row]:
    return [
        {
            "key": f"trip:{t.group_id}",
            "label": t.name,
            "cents": t.cents,
            "first": t.first,
            "last": t.last,
            "days": t.days,
            "per_day_cents": t.per_day_cents,
        }
        for t in lines
    ]


def _merchant_report(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    category: int | None,
    *,
    profiles_only: bool,
    lens: Lens,
) -> dict:
    if category is not None:
        raise LedgerError("invalid_category", "category is not offered for by=top_merchants")
    rows = merchant_rows(
        insights.top_merchants(group, date_from, date_to, profiles_only=profiles_only, lens=lens)
    )
    return _report(group, date_from, date_to, rows, totals=False)


def _no_compare(compare: str | None) -> None:
    if compare is not None:
        raise LedgerError("invalid_compare", "compare is offered for by=category only")


def group_report(
    group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    by: str,
    level: int = 1,
    *,
    compare: str | None = None,
    category: int | None = None,
    today: datetime.date | None = None,
    lens: Lens = EVERYONE,
) -> dict:
    _check_by(by, BY)
    check_person(group, lens)
    scope = Scope(group, home=False, lens=lens)
    if by == "year":
        _no_compare(compare)
        return _year_report(scope, today or datetime.date.today())
    if by == "day":
        return _day_report(group, compare, category, lens)
    check_range(date_from, date_to)
    if by != "category":
        _no_compare(compare)
    if by == "subscriptions":
        return _subscription_report(
            scope, date_from, date_to, today or timezone.localdate(), category
        )
    if by == "top_merchants":
        return _merchant_report(group, date_from, date_to, category, profiles_only=False, lens=lens)
    check_category(category)
    short = category is not None
    if by == "member":
        rows = _member_rows(
            analytics.spending_by_member(group, date_from, date_to, category=category, lens=lens)
        )
    elif by == "category":

        def read(f: datetime.date, t: datetime.date) -> dict:
            return analytics.spending_by_category(
                group, f, t, level=level, category=category, lens=lens
            )

        def label(totals: Mapping[Any, int]) -> list[Row]:
            return _category_rows(totals, level, {}, short)

        if compare is not None:
            then = insights.compare_range(date_from, date_to, compare)
            rows, changes = _with_compare(read(date_from, date_to), read(*then), label)
            return _report(
                group,
                date_from,
                date_to,
                rows,
                today,
                compare=_compare_block(then, rows),
                changes=changes,
            )
        rows = label(read(date_from, date_to))
    elif by == "month":
        rows = _month_rows(
            analytics.spending_by_month(group, date_from, date_to, category=category, lens=lens)
        )
    elif by == "fixed_flexible":
        fixed, flexible = insights.fixed_flexible(scope, date_from, date_to, category=category)
        rows = _fixed_flexible_rows(fixed, flexible)
    elif by == "top_expenses":
        found = analytics.top_expenses(group, date_from, date_to, category=category, lens=lens)
        return _report(group, date_from, date_to, _top_rows(found), totals=False)
    else:
        totals = analytics.spending_by_member_and_category(
            group, date_from, date_to, level=level, category=category, lens=lens
        )
        rows = _nested_rows(totals, level)
    return _report(group, date_from, date_to, rows, today)


def _compare_block(then: tuple[datetime.date, datetime.date], rows: list[Row]) -> dict:
    return {"from": then[0], "to": then[1], "total_cents": sum(r["compare_cents"] for r in rows)}


def home_report(
    main_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    by: str,
    trips: str = "lines",
    level: int = 1,
    *,
    compare: str | None = None,
    category: int | None = None,
    today: datetime.date | None = None,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> dict:
    _check_by(by, HOME_BY)
    home._check_trips(trips)
    check_person(main_group, lens)
    scope = Scope(main_group, home=True, trips=trips, viewer=viewer, lens=lens)  # type: ignore[arg-type]
    if by == "year":
        _no_compare(compare)
        return _year_report(scope, today or datetime.date.today())
    check_range(date_from, date_to)
    if by != "category":
        _no_compare(compare)
    if by == "subscriptions":
        return _subscription_report(
            scope, date_from, date_to, today or timezone.localdate(), category
        )
    if by == "top_merchants":
        # Main group only: a trip is a trip line, and the tap opens the main group's list.
        return _merchant_report(
            main_group, date_from, date_to, category, profiles_only=True, lens=lens
        )
    check_category(category)
    if by == "member":
        rows = _member_rows(
            home.home_spending_by_member(
                main_group, date_from, date_to, trips, category=category, viewer=viewer, lens=lens
            )
        )
    elif by == "category":
        short = category is not None
        trip_names = (
            {t.group_id: t.name for t in home.linked_trips(main_group, viewer=viewer)}
            if trips == "lines"
            else {}
        )

        def read(f: datetime.date, t: datetime.date) -> dict:
            return home.home_spending_by_category(
                main_group, f, t, trips, level, category=category, viewer=viewer, lens=lens
            )

        def label(totals: Mapping[Any, int]) -> list[Row]:
            return _category_rows(totals, level, trip_names, short)

        if compare is not None:
            then = insights.compare_range(date_from, date_to, compare)
            rows, changes = _with_compare(read(date_from, date_to), read(*then), label)
            return _report(
                main_group,
                date_from,
                date_to,
                rows,
                today,
                compare=_compare_block(then, rows),
                changes=changes,
            )
        rows = label(read(date_from, date_to))
    elif by == "month":
        rows = _month_rows(
            home.home_spending_by_month(
                main_group, date_from, date_to, trips, category=category, viewer=viewer, lens=lens
            )
        )
    elif by == "fixed_flexible":
        fixed, flexible = insights.fixed_flexible(scope, date_from, date_to, category=category)
        rows = _fixed_flexible_rows(fixed, flexible)
    elif by == "trip":
        rows = trip_rows(insights.trips(main_group, date_from, date_to, viewer=viewer, lens=lens))
        return _report(main_group, date_from, date_to, rows)
    else:
        found = home.home_top_expenses(
            main_group, date_from, date_to, trips, category=category, viewer=viewer, lens=lens
        )
        return _report(main_group, date_from, date_to, _top_rows(found), totals=False)
    return _report(main_group, date_from, date_to, rows, today)


def trip_report(
    main_group: Group,
    trip_group: Group,
    date_from: datetime.date,
    date_to: datetime.date,
    level: int = 1,
    by: str = "member_category",
    *,
    viewer: Profile,
    lens: Lens = EVERYONE,
) -> dict:
    _check_by(by, TRIP_BY)
    check_person(main_group, lens)
    check_range(date_from, date_to)
    if by == "top_expenses":
        found = home.home_top_expenses(
            main_group, date_from, date_to, only_group_id=trip_group.id, viewer=viewer, lens=lens
        )
        return _report(main_group, date_from, date_to, _top_rows(found), totals=False)
    totals = home.home_trip_breakdown(
        main_group, trip_group, date_from, date_to, level, viewer=viewer, lens=lens
    )
    if by == "category":
        merged: dict[int, int] = {}
        for inner in totals.values():
            for category_id, cents in inner.items():
                merged[category_id] = merged.get(category_id, 0) + cents
        rows = _category_rows(merged, level, {})
    else:
        rows = _nested_rows(totals, level)
    return _report(main_group, date_from, date_to, rows)
