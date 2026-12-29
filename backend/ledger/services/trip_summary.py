"""What a trip cost, when it is over, and the viewer's trips next to each other (082, ADR 037).

Nothing is calculated here that Insights or the trip card also shows: every figure is read from
their services, and this module only picks and divides. The total holds every live expense of the
group, whatever its date: that is what the trip cost. Only the days follow the trip's dates.

"Per person per day" counts everybody with a share in at least one expense, for all days. Who was
there when is not known, and a guess from the shares would change with every dinner.

Whether the trip is finished is not decided here: the answers carry `finished_from`, and the
device compares it with its own date, as the card does.
"""

import datetime
from typing import Any

from accounts.models import Profile
from ledger.errors import LedgerError
from ledger.models import Group, GroupKind, Member
from ledger.services import (
    analytics,
    analytics_report,
    group_list,
    insights,
    people,
    rates,
    trips,
)
from ledger.services.analytics import Lens
from ledger.services.insights import div_half_even
from ledger.services.one_moment import one_moment

TOP = 5
# For somebody without a main group: rates are stored against it, so every currency has one.
FALLBACK_CURRENCY = "EUR"
D = datetime.date


def averages(total: int, days: int | None, people_count: int) -> tuple[int | None, int | None]:
    """(per day, per person per day), each divided once from the total. The summary and the
    comparison both come here, so they cannot differ."""
    if not days:
        return None, None
    per_person = div_half_even(total, days * people_count) if people_count else None
    return div_half_even(total, days), per_person


def _top_day(group: Group, span: trips.Span, items: list[trips.Item]) -> dict | None:
    if span.first is None or span.last is None:
        return None
    spent = analytics.spending_by_day(group, span.first, span.last)
    if not any(spent.values()):
        return None
    day = min(spent, key=lambda d: (-spent[d], d))
    advance = sum(i.cents for i in items if i.date == day and i.reason is not None)
    return {"date": day, "cents": spent[day], "advance_cents": advance}


def _people(group: Group, me: Member, dates: tuple[D, D], days: int | None) -> list[dict]:
    spent = analytics.spending_by_member(group, *dates)
    paid = analytics.spending_by_member(group, *dates, lens=Lens(measure="paid"))
    shared_in = analytics.sharers_by_group([group.pk]).get(group.pk, {})
    slots = people.color_slots(group, me.profile)
    return [
        {
            "person": m.pk,
            "label": m.display_name,
            "color_slot": slots[m.pk],
            "spent_cents": spent[m.pk],
            "paid_cents": paid[m.pk],
            "per_day_cents": averages(spent[m.pk], days, 1)[0],
            "expense_count": shared_in.get(m.pk, 0),
        }
        for m in group.members.order_by("id")
    ]


def _budgets(group: Group, me: Member, spent: dict[int | None, int]) -> list[dict]:
    """The budgets `trips.visible` lets me see, each against what it was for."""
    return [
        {
            "person_id": v.person_id,
            "person_name": v.person_name,
            "mine": v.mine,
            "amount_cents": v.budget.amount_cents,
            "spent_cents": spent[v.person_id],
            "left_cents": v.budget.amount_cents - spent[v.person_id],
        }
        for v in trips.views_for(group, me)
        if v.budget is not None
    ]


def _dates(group: Group, span: trips.Span) -> tuple[D, D] | None:
    """The range Insights needs to show the same: all expenses and all days of the trip."""
    known = [d for d in (*(insights.expense_span(group) or ()), span.first, span.last) if d]
    return (min(known), max(known)) if known else None


@one_moment()
def report(group: Group, me: Member) -> dict[str, Any]:
    trips.require_trip(group)
    span = trips.spans([group])[group.pk]
    dates = _dates(group, span)
    # Without a date there is no expense either: any range gives zeros.
    asked = dates or (D.min, D.min)
    items = trips.items_of(group)
    total = analytics.spending_total(group, *asked)
    advance = sum(i.cents for i in items if i.reason is not None)
    persons = _people(group, me, asked, span.days)
    counted = sum(1 for p in persons if p["expense_count"])
    per_day, per_person_day = averages(total, span.days, counted)
    categories = analytics_report._category_rows(
        analytics.spending_by_category(group, *asked), 1, {}
    )
    spent: dict[int | None, int] = {p["person"]: p["spent_cents"] for p in persons}
    return {
        "currency": group.currency,
        "start_date": group.trip_start,
        "end_date": group.trip_end,
        "finished_from": span.finished_from,
        "first": span.first,
        "last": span.last,
        "days": span.days,
        "from": dates and dates[0],
        "to": dates and dates[1],
        "expense_count": len(items),
        "total_cents": total,
        "per_day_cents": per_day,
        "people_count": counted,
        "per_person_day_cents": per_person_day,
        "advance_cents": advance,
        "on_spot_cents": total - advance,
        "on_spot_per_day_cents": averages(total - advance, span.days, 1)[0],
        "categories": categories,
        "people": persons,
        "top_day": _top_day(group, span, items),
        "top_expenses": analytics_report._top_rows(
            analytics.top_expenses(group, *asked, limit=TOP)
        ),
        "budgets": _budgets(group, me, {**spent, None: total}),
        "settled": group_list.is_settled(group),
    }


# ---- compare ----


def _in_currency(
    found: list[Group], spent: dict[int, dict[D, int]], currency: str
) -> dict[int, int | None]:
    """Each trip's total in one currency, every day at its own rate as in Home. None: a rate is
    missing. One read of rates per currency, however many trips there are."""
    out: dict[int, int | None] = {}
    for foreign in {g.currency for g in found}:
        group_ids = [g.pk for g in found if g.currency == foreign]
        dates = [d for i in group_ids for d in spent.get(i, {})]
        if not dates:
            out |= dict.fromkeys(group_ids, 0)
            continue
        convert = rates.range_converter(foreign, currency, min(dates), max(dates))
        for i in group_ids:
            try:
                out[i] = sum(convert(day, cents) for day, cents in spent.get(i, {}).items())
            except LedgerError:
                out[i] = None  # the trip keeps its own figures
    return out


@one_moment()
def compare(profile: Profile | None, guest_member_ids: list[int]) -> dict[str, Any]:
    """The trips this session is in, newest first, with the figures of their summaries."""
    mine = group_list.groups_of(profile, guest_member_ids)
    found = [g for g in mine.order_by("id") if g.kind == GroupKind.TRIP]
    ids = [g.pk for g in found]
    main = profile.main_group if profile is not None else None
    currency = main.currency if main is not None else FALLBACK_CURRENCY
    span = trips.spans(found)
    spent = analytics.spending_by_group_and_day(ids)
    sharers = analytics.sharers_by_group(ids)
    converted = _in_currency(found, spent, currency)
    rows = []
    for g in found:
        days, count = span[g.pk].days, len(sharers.get(g.pk, {}))
        total, same = sum(spent.get(g.pk, {}).values()), converted[g.pk]
        rows.append(
            {
                "group_id": g.pk,
                "name": g.name,
                "currency": g.currency,
                "finished_from": span[g.pk].finished_from,
                "first": span[g.pk].first,
                "last": span[g.pk].last,
                "days": days,
                "people_count": count,
                "total_cents": total,
                "per_person_day_cents": averages(total, days, count)[1],
                "converted": None
                if same is None
                else {
                    "total_cents": same,
                    "per_person_day_cents": averages(same, days, count)[1],
                },
            }
        )
    rows.sort(key=lambda r: (r["last"] or D.min, r["group_id"]), reverse=True)
    return {"currency": currency, "trips": rows}
