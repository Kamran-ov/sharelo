import datetime
from typing import Any

from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import exceptions
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from accounts.api.throttles import LinkThrottle
from accounts.models import Profile
from accounts.services import limits
from accounts.services.access import (
    add_guest_member,
    guest_ids,
    is_confirmed,
    member_for,
    remember_invite,
    require_confirmed,
)
from ledger.api import serializers as sz
from ledger.api.access import GroupScopedView, profile_of, require_profile
from ledger.api.presets import to_service_preset
from ledger.errors import LedgerError
from ledger.models import (
    Budget,
    BudgetPeriod,
    Category,
    CategoryDefault,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    GroupKind,
    GroupLink,
    Member,
    Receipt,
    RecurringRule,
    Settlement,
    SplitType,
)
from ledger.services import (
    analytics_report,
    balances,
    budgets,
    categories,
    descriptions,
    expenses,
    group_list,
    groups,
    look_ahead,
    notifications,
    people,
    rates,
    receipts,
    recurring,
    search,
    subscriptions,
    summary,
    tracked,
    trips,
    year_review,
)
from ledger.services.analytics import KINDS, MEASURES, Lens
from ledger.services.insights import Scope
from ledger.services.sharing import all_ids, default_split, people_of, sharing_ids
from ledger.services.splits import split_for_preset
from sharelo import params as params_

PAGE_SIZE = 50
_ORIGINAL_KEYS = expenses.ORIGINAL_KEYS


def today() -> datetime.date:
    return timezone.localdate()


def _group_detail(request, group: Group, me: Member | None) -> dict:
    profile = profile_of(request)
    link = (
        GroupLink.objects.filter(profile=profile, sub_group=group).first()
        if profile is not None
        else None
    )
    slots = people.color_slots(group, profile)
    in_demo = getattr(request, "demo", None) is not None
    can_invite = not in_demo and (profile is None or is_confirmed(profile))
    return {
        **_group_summary(profile, group, link.active if link is not None else None),
        # 084: an account that never confirmed its address cannot invite anybody;
        # 085: nor can a demo.
        "share_token": group.share_token if can_invite else None,
        "can_invite": can_invite,
        "members": [
            {
                **_member_row(m),
                "color_slot": slots[m.id],
                "can_end_access": me is not None and groups.can_end_access(me, m),
                "can_restore_access": me is not None and groups.can_restore_access(me, m),
            }
            for m in group.members.order_by("id")
        ],
        "my_member_id": me.id if me else None,
        "receipt_storage": vars(receipts.storage(group)),
        "paused_rules": recurring.paused_by_the_app(group),
        "trip_start": group.trip_start if group.kind == GroupKind.TRIP else None,
    }


def _member_row(m: Member) -> dict:
    return {
        "id": m.id,
        "display_name": m.display_name,
        "profile_id": m.profile_id,
        "is_guest": m.profile_id is None,
        "status": m.claim_state,
    }


def _member_count(group: Group) -> int:
    # The list annotates `member_count` in its one query; the detail counts. Same rule either way.
    count = getattr(group, "member_count", None)
    return group.members.count() if count is None else count


def _group_summary(profile, group: Group, link_active: bool | None) -> dict:
    return {
        "id": group.id,
        "name": group.name,
        "currency": group.currency,
        "is_main": profile is not None and profile.main_group_id == group.id,
        "link_active": link_active,
        "is_solo": _member_count(group) == 1,
        "kind": group.kind,
        "pantry_on": group.pantry_on,
    }


@extend_schema(methods=["GET"], responses=sz.GroupListRowSerializer(many=True))
@extend_schema(
    methods=["POST"], request=sz.GroupCreateSerializer, responses=sz.GroupDetailSerializer
)
class GroupListView(CsrfProtectedAPIView):
    def get(self, request):
        profile = profile_of(request)
        rows = group_list.list_rows(profile, guest_ids(request), today())
        return Response(
            [
                {
                    **_group_summary(profile, r.group, r.link_active),
                    "member_count": r.member_count,
                    "my_net_cents": r.my_net_cents,
                    "last_activity": r.last_activity,
                    "first_date": r.first_date,
                    "last_date": r.last_date,
                    "years": r.years,
                    "settled": r.settled,
                    "has_my_personal": r.has_my_personal,
                    "hidden_for_me": r.hidden_for_me,
                    "section": r.section,
                }
                for r in rows
            ]
        )

    def post(self, request):
        profile = require_profile(request)
        data = sz.GroupCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        as_main = data.validated_data.get("as_main", profile.main_group_id is None)
        group = trips.create_group_with_trip(
            profile,
            data.validated_data["name"],
            data.validated_data["currency"],
            as_main=as_main,
            kind=data.validated_data.get("kind"),
            trip=data.validated_data.get("trip"),
            pantry_on=data.validated_data.get("pantry_on", False),
        )
        profile.refresh_from_db()
        me = Member.objects.get(group=group, profile=profile)
        return Response(_group_detail(request, group, me), status=201)


@extend_schema(methods=["GET"], responses=sz.GroupDetailSerializer)
@extend_schema(
    methods=["PATCH"], request=sz.GroupPatchSerializer, responses=sz.GroupDetailSerializer
)
class GroupDetailView(GroupScopedView):
    def get(self, request, group_id):
        return Response(_group_detail(request, self.group, self.me))

    def patch(self, request, group_id):
        """056: the group's type; 093: the switch for Pantry & meals."""
        require_profile(request)
        data = sz.GroupPatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        changes = data.validated_data
        if not changes:
            raise LedgerError("invalid_request", "nothing to change")
        with transaction.atomic():
            if "kind" in changes:
                groups.set_kind(self.group, changes["kind"])
            if "pantry_on" in changes:
                groups.switch_pantry(self.group, changes["pantry_on"])
        return Response(_group_detail(request, self.group, self.me))


@extend_schema(request=sz.HideSerializer, responses=sz.HideResultSerializer)
class HideView(GroupScopedView):
    """Hides or unhides the group in this person's own list (056)."""

    def post(self, request, group_id):
        profile = require_profile(request)
        data = sz.HideSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        pref = groups.set_hidden(profile, self.group, data.validated_data["hidden"])
        return Response({"hidden": pref.hidden_at is not None})


@extend_schema(request=sz.LinkSerializer, responses=sz.LinkResultSerializer)
class LinkView(GroupScopedView):
    def post(self, request, group_id):
        profile = require_profile(request)
        data = sz.LinkSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        link = groups.set_link_active(profile, self.group, data.validated_data["active"])
        return Response({"link_active": link.active})


@extend_schema(request=None, responses=sz.MakeMainResultSerializer)
class MakeMainView(GroupScopedView):
    """The signed-in person's main group (Home) becomes this group (051, ADR 016)."""

    def post(self, request, group_id):
        profile = require_profile(request)
        updated = groups.set_main_group(profile, self.group)
        return Response({"main_group_id": updated.main_group_id})


@extend_schema(request=None, responses=sz.ShareLinkSerializer)
class ShareLinkView(GroupScopedView):
    """Replaces the group's share link (067): the old one stops working at once."""

    def post(self, request, group_id):
        require_confirmed(require_profile(request))
        return Response({"share_token": groups.replace_share_link(self.group)})


@extend_schema(request=None, responses=sz.GroupDetailSerializer)
class EndAccessView(GroupScopedView):
    """The person stops seeing the group; name, expenses and balance stay (067, ADR 025)."""

    def post(self, request, group_id, mid):
        require_profile(request)
        paused = groups.end_access(self.group, self.me, mid)
        notifications.notify_rules_paused(paused, self.me)
        self.group.refresh_from_db()
        return Response(_group_detail(request, self.group, self.me))


@extend_schema(request=None, responses=sz.GroupDetailSerializer)
class RestoreAccessView(GroupScopedView):
    """Undo: the name can be taken again through the share link (076, ADR 032)."""

    def post(self, request, group_id, mid):
        require_confirmed(require_profile(request))
        groups.restore_access(self.group, self.me, mid)
        return Response(_group_detail(request, self.group, self.me))


@extend_schema(request=sz.LeaveSerializer, responses=sz.LeaveResultSerializer)
class LeaveView(GroupScopedView):
    """The caller's own access ends; guests too. An open balance needs a yes (076)."""

    def post(self, request, group_id):
        data = sz.LeaveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        paused = groups.leave_group(self.group, self.me, data.validated_data["accept_open_balance"])
        # Their account is off the group already, so everybody left is one of the others.
        notifications.notify_rules_paused(paused)
        return Response({"left": True})


def _group_by_token(token: str) -> Group:
    group = Group.objects.filter(share_token=token).first()
    if group is None:
        raise LedgerError("not_found")
    return group


@method_decorator(ensure_csrf_cookie, name="get")
class JoinView(CsrfProtectedAPIView):
    throttle_classes = [LinkThrottle]

    @extend_schema(responses=sz.JoinPreviewSerializer)
    def get(self, request, token):
        group = _group_by_token(token)
        # Opening a share link is the invite that lets this session create an account.
        remember_invite(request, group)
        members = list(group.members.order_by("id"))
        return Response(
            {
                "group_name": group.name,
                "currency": group.currency,
                "member_names": [m.display_name for m in members],
                "unclaimed_members": [
                    {"id": m.id, "display_name": m.display_name}
                    for m in members
                    if m.claim_state == "unclaimed"
                ],
            }
        )

    @extend_schema(request=sz.JoinSerializer, responses=sz.JoinResultSerializer)
    def post(self, request, token):
        group = _group_by_token(token)
        data = sz.JoinSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        name = data.validated_data["display_name"]
        profile = profile_of(request)
        existing = member_for(request, group)
        if existing is not None:
            member = existing
        else:
            member = groups.join_group_by_token(token, name, profile)
            if profile is None:
                add_guest_member(request, member)
        return Response({"group_id": group.id, "member_id": member.id})


@extend_schema(request=sz.ClaimSerializer, responses=sz.JoinResultSerializer)
class ClaimView(CsrfProtectedAPIView):
    throttle_classes = [LinkThrottle]

    def post(self, request, token):
        data = sz.ClaimSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        profile = profile_of(request)
        member = groups.claim_member(
            token,
            data.validated_data["member_id"],
            guest_ids(request),
            profile,
        )
        if profile is None:
            add_guest_member(request, member)
        return Response({"group_id": member.group_id, "member_id": member.id})


@extend_schema(request=sz.JoinSerializer, responses=sz.MemberSerializer)
class MemberListView(GroupScopedView):
    def post(self, request, group_id):
        data = sz.JoinSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        member = groups.add_placeholder_member(
            self.group, data.validated_data["display_name"], self.me
        )
        return Response(_member_row(member), status=201)


class CategoryDefaultsView(GroupScopedView):
    # The body is an object keyed by category id, not a list (039 shape guard).
    @extend_schema(responses={200: sz.CATEGORY_DEFAULTS_MAP})
    def get(self, request, group_id):
        rows = CategoryDefault.objects.filter(group=self.group)
        return Response(
            {str(r.category_id): {"preset": r.split_type, "params": r.split_params} for r in rows}
        )

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: sz.CATEGORY_DEFAULTS_MAP},
    )
    def put(self, request, group_id):
        if not isinstance(request.data, dict):
            raise exceptions.ParseError("expected an object keyed by category id")
        member_ids = sharing_ids(self.group)
        # A default that names somebody without access is kept (076): the page sends every stored
        # default back when one changes, and an undo makes it work again.
        named = all_ids(self.group)
        stored = set(
            CategoryDefault.objects.filter(group=self.group).values_list("category_id", flat=True)
        )
        parsed: list[tuple[int, str, dict[str, Any]]] = []
        for key, value in request.data.items():
            body = sz.CategoryDefaultSerializer(data=value)
            body.is_valid(raise_exception=True)
            try:
                category_id = int(key)
            except ValueError as exc:
                raise exceptions.ParseError("keys must be category ids") from exc
            split_type, params = to_service_preset(
                body.validated_data["preset"],
                body.validated_data.get("params"),
                self.me.id,
                member_ids,
            )
            # Dry run: a bad default fails when saved, not on the next expense.
            split_for_preset(split_type, 100, member_ids, self.me.id, params, named)
            if not Category.objects.filter(pk=category_id).exists():
                raise LedgerError("not_found")
            categories.require_usable_id(
                self.household, category_id, keep=category_id if category_id in stored else None
            )
            parsed.append((category_id, split_type, params))
        with transaction.atomic():
            CategoryDefault.objects.filter(group=self.group).delete()
            CategoryDefault.objects.bulk_create(
                [
                    CategoryDefault(group=self.group, category_id=c, split_type=t, split_params=p)
                    for c, t, p in parsed
                ]
            )
        return self.get(request, group_id)


_KIND_PARAM = OpenApiParameter(
    "kind",
    str,
    enum=list(KINDS),
    description="personal = exactly one member has a share > 0; default all (063)",
)


def _kind(raw) -> str:
    kind = params_.choice_param(raw, "kind", KINDS, default="all")
    assert kind is not None
    return kind


_FILTER_PARAMS = (
    ("date_from", "from"),
    ("date_to", "to"),
    ("category", "category"),
    ("member", "member"),
    ("merchant", "merchant"),
    ("page", "page"),
    ("q", "q"),
    ("payer", "payer"),
    ("min_amount", "min_amount"),
    ("max_amount", "max_amount"),
    ("source", "source"),
    ("share_of", "share_of"),
    ("group", "group"),
)


def _filters(
    request, sorts: tuple[str, ...] = search.SORTS, *, home: bool = False, paged: bool = True
) -> tuple[search.ExpenseFilters, int, str]:
    """The query string as `ExpenseFilters`, the page and the sort; all filter rules live in the
    service."""
    raw = request.query_params
    sort = params_.choice_param(raw, "sort", sorts, default="-date")
    assert sort is not None
    unread = {k for k, read in (("group", home), ("page", paged)) if not read}
    q = sz.ExpenseQuerySerializer(
        data={k: raw[src] for k, src in _FILTER_PARAMS if k not in unread and src in raw}
    )
    q.is_valid(raise_exception=True)
    d = q.validated_data
    filters = search.ExpenseFilters(
        q=search.tokens(d["q"]) if "q" in d else (),
        category=d.get("category"),
        merchant=d.get("merchant"),
        payer=d.get("payer"),
        member=d.get("member"),
        date_from=d.get("date_from"),
        date_to=d.get("date_to"),
        min_cents=d.get("min_amount"),
        max_cents=d.get("max_amount"),
        source=d.get("source"),
        split_types=search.split_types_param(raw.get("split_type")),
        share_of=d.get("share_of"),
        kind=_kind(raw),
        group=d.get("group"),
        has_receipt=params_.choice_param(raw, "has_receipt", ("0", "1"), default="0") == "1",
        our_paid=home and params_.choice_param(raw, "our_paid", ("0", "1"), default="0") == "1",
    )
    return filters, d.get("page", 1), sort


_LIST_PARAMS = [
    OpenApiParameter("from", datetime.date),
    OpenApiParameter("to", datetime.date),
    OpenApiParameter("category", int, description="a level-1 id includes its children"),
    OpenApiParameter("member", int, description="paid or owes"),
    OpenApiParameter(
        "merchant",
        str,
        description="a merchant_key: shop expenses with a Home share (Top shops)",
    ),
    OpenApiParameter(
        "q", str, description="every word in description, notes or shop; case/accent-free"
    ),
    OpenApiParameter("min_amount", int, description="integer cents, inclusive"),
    OpenApiParameter("max_amount", int, description="integer cents, inclusive"),
    OpenApiParameter("source", str, enum=list(search.SOURCES)),
    OpenApiParameter(
        "split_type",
        str,
        description="comma-separated split types (equal,personal,…); any of them (057)",
    ),
    _KIND_PARAM,
    OpenApiParameter("has_receipt", int, enum=[0, 1], description="1: with a photo or PDF (070)"),
    OpenApiParameter("page", int),
]


def _sort_param(sorts: tuple[str, ...]) -> OpenApiParameter:
    return OpenApiParameter(
        "sort",
        str,
        enum=list(sorts),
        description="default -date; ties by id in the same direction (053, 057)",
    )


def _expense_qs(group: Group, manager=Expense.objects):
    return _with_rows(manager.filter(group=group))


def _with_rows(qs):
    return qs.prefetch_related(
        Prefetch("payers", queryset=ExpensePayer.objects.order_by("id")),
        Prefetch("splits", queryset=ExpenseSplit.objects.order_by("id")),
        Prefetch("receipts", queryset=Receipt.objects.order_by("id")),
    )


class ExpenseListView(GroupScopedView):
    @extend_schema(
        parameters=[
            *_LIST_PARAMS,
            _sort_param(search.SORTS),
            OpenApiParameter("payer", int, description="a member of this group who paid"),
            OpenApiParameter("share_of", int, description="a member with a share > 0 (063)"),
        ],
        responses=sz.ExpensePageSerializer,
    )
    def get(self, request, group_id):
        filters, page, sort = _filters(request)
        profile = profile_of(request)
        found = search.group_search(
            self.group,
            filters,
            page,
            PAGE_SIZE,
            _with_rows,
            sort,
            me=self.me,
            main_group_id=profile.main_group_id if profile else None,
        )
        rows = found.rows
        months = {r.date.strftime("%Y-%m") for r in rows}
        return Response(
            {
                "count": found.summary.count,
                "page": page,
                "month_totals": expenses.month_totals(found.matched, months),
                "summary": vars(found.summary),
                "results": sz.ExpenseOutSerializer(rows, many=True).data,
            }
        )

    @extend_schema(
        request=sz.ExpenseCreateSerializer,
        responses={201: sz.ExpenseOutSerializer, 200: sz.ExpenseOutSerializer},
    )
    def post(self, request, group_id):
        sent = sz.ClientIdSerializer(data=request.data)
        sent.is_valid(raise_exception=True)
        client_id = sent.validated_data.get("client_id")
        if client_id is not None:
            known = expenses.find_by_client_id(self.group, client_id)
            if known is not None:
                return Response(_expense_body(known))
        solo = groups.check_solo_body(self.group, _keys(request), groups.SOLO_SPLIT_KEYS)
        data = sz.ExpenseCreateSerializer(data=request.data, context={"solo": solo is not None})
        data.is_valid(raise_exception=True)
        d = data.validated_data
        categories.require_usable(self.household, d["category"])
        who = limits.whom(self.group, self.me.profile)
        expense, is_new = expenses.create_once(
            self.group,
            client_id,
            lambda external_id: _create_expense(self.group, d, solo, external_id, who.profile),
            who,
        )
        if is_new:
            notifications.notify_expense_added(expense, self.me)
        return Response(_expense_body(expense), status=201 if is_new else 200)


class ExpenseByClientIdView(GroupScopedView):
    """Takes back an expense whose answer got lost (073). 204 also when it never arrived."""

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, client_id):
        expenses.delete_by_client_id(self.group, client_id)
        return Response(status=204)


class ExpenseBulkView(GroupScopedView):
    """Desktop bulk bar (053): one transaction, all or nothing (`expenses.bulk_update`)."""

    @extend_schema(request=sz.ExpenseBulkSerializer, responses=sz.ExpenseBulkResultSerializer)
    def post(self, request, group_id):
        data = sz.ExpenseBulkSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if d.get("category") is not None:
            categories.require_usable(self.household, d["category"])
        n = expenses.bulk_update(self.group, d["ids"], d["action"], d.get("category"))
        return Response({"updated": n} if d["action"] == "set_category" else {"deleted": n})


class DescriptionListView(GroupScopedView):
    """What each description was last filed as (069): the add form's chips and suggestions."""

    @extend_schema(
        parameters=[OpenApiParameter("text", str, description="only this text's shop key")],
        responses=sz.DescribedSerializer(many=True),
    )
    def get(self, request, group_id):
        text = params_.text_param(request.query_params, "text", max_length=300)
        rows = descriptions.last_used(self.group, self.household, text=text)
        return Response(sz.DescribedSerializer(rows, many=True).data)


class RateView(GroupScopedView):
    @extend_schema(
        parameters=[OpenApiParameter("currency", str), OpenApiParameter("date", datetime.date)],
        responses=sz.RateOutSerializer,
    )
    def get(self, request, group_id):
        query = sz.RateQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        currency, date = query.validated_data["currency"], query.validated_data["date"]
        if currency == self.group.currency:
            raise LedgerError("invalid_request", "the expense currency is the group currency")
        value = rates.rate(date, currency, self.group.currency)
        # EUR is the base of every stored rate: 1 by definition, so it reports as fixed.
        source = rates.rate_source(date, currency) if currency != "EUR" else "fixed"
        return Response({"currency": currency, "date": date, "rate": str(value), "source": source})


def _expense_body(expense: Expense) -> dict:
    fresh = _expense_qs(expense.group, Expense.all_objects).get(pk=expense.pk)
    return sz.ExpenseOutSerializer(fresh).data


def _keys(request) -> list[str]:
    return list(request.data.keys()) if hasattr(request.data, "keys") else []


def _create_expense(
    group: Group,
    d: dict[str, Any],
    solo: Member | None,
    external_id: str | None,
    counts_for: Profile | None,
) -> Expense:
    common: dict[str, Any] = {
        "counts_for": counts_for,
        "description": d["description"],
        "currency": group.currency,
        "date": d["date"],
        "category": d["category"],
        "notes": d.get("notes", ""),
        "per_day": d.get("per_day"),
        "external_id": external_id,
        **{k: d[k] for k in _ORIGINAL_KEYS if k in d},
    }
    if "payers" in d:
        return expenses.create_expense(
            group,
            amount_cents=d["amount_cents"],
            payers=d["payers"],
            splits=d["splits"],
            split_type=d["split_type"],
            **common,
        )
    if solo is not None:
        return expenses.create_expense_from_preset(
            group,
            preset=SplitType.PERSONAL,
            payer_id=solo.pk,
            member_ids=[solo.pk],
            params={},
            amount_cents=d.get("amount_cents"),
            **common,
        )
    member_ids = sharing_ids(group)
    payer = d["payer_member"]
    if "preset" in d:
        preset, params = d["preset"], d.get("params")
    else:
        preset, params = default_split(group, d["category"], member_ids)
    split_type, service_params = to_service_preset(preset, params, payer, member_ids)
    return expenses.create_expense_from_preset(
        group,
        preset=split_type,
        payer_id=payer,
        member_ids=member_ids,
        params=service_params,
        # A late bill may name somebody whose access ended, on purpose (076).
        named=all_ids(group),
        amount_cents=d.get("amount_cents"),
        **common,
    )


class ExpenseDetailView(GroupScopedView):
    def _get(self, eid: int, manager=Expense.objects) -> Expense:
        expense = _expense_qs(self.group, manager).filter(pk=eid).first()
        if expense is None:
            raise LedgerError("not_found")
        return expense

    @extend_schema(request=sz.ExpenseWriteSerializer, responses=sz.ExpenseOutSerializer)
    def patch(self, request, group_id, eid):
        expense = self._get(eid)
        solo = groups.check_solo_body(self.group, _keys(request), groups.SOLO_SPLIT_KEYS)
        data = sz.ExpenseWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        if "category" in data.validated_data:
            categories.require_usable(
                self.household, data.validated_data["category"], keep=expense.category_id
            )
        _update_expense(self.group, expense, data.validated_data, solo)
        return Response(_expense_body(expense))

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, eid):
        expenses.delete_expense(self._get(eid, Expense.all_objects))
        return Response(status=204)


def _update_expense(
    group: Group, e: Expense, d: dict[str, Any], solo: Member | None = None
) -> None:
    """Translate API presets, then let the service merge the body over the stored expense."""
    member_ids = sharing_ids(group)
    changes = dict(d)
    if "preset" in changes:
        payer = changes.get("payer_member")
        if payer is None:
            current = list(e.payers.values_list("member_id", flat=True))
            if len(current) != 1:
                raise LedgerError("invalid_request", "send payers+splits for a multi-payer expense")
            payer = current[0]
        changes["preset"], changes["params"] = to_service_preset(
            changes["preset"], changes.get("params"), payer, people_of(e, member_ids)
        )
    expenses.patch_expense(e, changes, member_ids=member_ids, solo_member=solo)


class BalancesView(GroupScopedView):
    @extend_schema(responses=sz.BalancesSerializer)
    def get(self, request, group_id):
        if groups.is_solo(self.group):
            return Response(
                {"currency": self.group.currency, "nets": {}, "transfers": [], "members": []}
            )
        rows = balances.member_summaries(self.group)  # one read for the whole answer (078)
        nets = {mid: row["net"] for mid, row in rows.items()}
        members = {m.id: m for m in self.group.members.select_related("profile")}
        viewer = self.me
        home = None
        if viewer.profile is not None and viewer.profile.main_group_id is not None:
            home = Group.objects.filter(pk=viewer.profile.main_group_id).first()
        transfers = []
        for f, t, c in balances.simplify_debts(nets):
            transfers.append(
                {
                    "from_member": f,
                    "to_member": t,
                    "amount_cents": c,
                    "can_move_to_home": groups.can_move_to_home(
                        self.group, home, viewer, members[f], members[t]
                    ),
                    "to_profile": members[t].profile_id,
                }
            )
        return Response(
            {
                "currency": self.group.currency,
                "nets": {str(m): c for m, c in nets.items()},
                "transfers": transfers,
                "members": [{"member_id": mid, **row} for mid, row in sorted(rows.items())],
            }
        )


class ShareSummaryView(GroupScopedView):
    """The shareable summary: totals, who pays whom and the last 10 expenses."""

    @extend_schema(responses=sz.ShareSummarySerializer)
    def get(self, request, group_id):
        groups.require_shared(self.group)
        return Response(sz.ShareSummarySerializer(summary.group_summary(self.group)).data)


class SettlementListView(GroupScopedView):
    @extend_schema(responses=sz.SettlementOutSerializer(many=True))
    def get(self, request, group_id):
        if groups.is_solo(self.group):
            return Response([])
        rows = (
            Settlement.objects.filter(group=self.group)
            .select_related("twin__group", "from_member__profile", "to_member__profile")
            .order_by("-date", "-id")
        )
        return Response(sz.SettlementOutSerializer(rows, many=True).data)

    @extend_schema(
        request=sz.SettlementWriteSerializer, responses={201: sz.SettlementOutSerializer}
    )
    def post(self, request, group_id):
        groups.require_shared(self.group)
        data = sz.SettlementWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        # Resolved inside the group: another group's member id reads as "not in group".
        sender = Member.objects.filter(group=self.group, pk=d["from_member"]).first()
        receiver = Member.objects.filter(group=self.group, pk=d["to_member"]).first()
        if sender is None or receiver is None:
            raise LedgerError("member_not_in_group", "settlement members must belong to the group")
        row = balances.record_settlement(
            self.group, sender, receiver, d["amount_cents"], d["date"], d.get("notes", "")
        )
        notifications.notify_settlement(row, self.me)
        return Response(sz.SettlementOutSerializer(row).data, status=201)


class SettlementDetailView(GroupScopedView):
    @extend_schema(responses={204: None})
    def delete(self, request, group_id, sid):
        groups.require_shared(self.group)
        balances.delete_settlement(self.group, sid)
        return Response(status=204)


class MoveToHomeView(GroupScopedView):
    @extend_schema(
        request=sz.MoveToHomeSerializer, responses={201: sz.SettlementOutSerializer(many=True)}
    )
    def post(self, request, group_id):
        profile = require_profile(request)
        groups.require_shared(self.group)
        data = sz.MoveToHomeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        target = type(profile).objects.filter(pk=d["to_profile"]).first()
        if target is None or not self.group.members.filter(profile=target).exists():
            # One answer for every account outside the group, real or not (067).
            raise LedgerError("not_a_member", "that person is not in this group")
        try:
            pair = groups.move_debt_to_home(
                self.group, profile, target, d["amount_cents"], d["date"]
            )
        except LedgerError as exc:
            if exc.code == "trip_is_main_group":
                raise LedgerError("not_a_sub_group", "move-to-home is for sub-groups") from exc
            raise
        return Response(sz.SettlementOutSerializer(pair, many=True).data, status=201)


class RecurringScopedView(GroupScopedView):
    def rule(self, rid: int) -> RecurringRule:
        rule = RecurringRule.objects.filter(group=self.group, pk=rid).first()
        if rule is None:
            raise LedgerError("not_found")
        return rule


def _rule_fields(
    group: Group, d: dict[str, Any], household: int | None, keep: int | None = None
) -> dict[str, Any]:
    fields = dict(d)
    if "category" in fields:
        categories.require_usable(household, fields["category"], keep=keep)
    if "payer" in fields:
        payer = Member.objects.filter(group=group, pk=fields["payer"]).first()
        if payer is None:
            raise LedgerError("not_a_member", f"payer {fields['payer']} is not in the group")
        fields["payer"] = payer
    return fields


class RuleListView(RecurringScopedView):
    @extend_schema(responses=sz.RuleOutSerializer(many=True))
    def get(self, request, group_id):
        rules = RecurringRule.objects.filter(group=self.group).order_by("id")
        return Response(sz.RuleOutSerializer(rules, many=True).data)

    @extend_schema(request=sz.RuleCreateSerializer, responses={201: sz.RuleOutSerializer})
    def post(self, request, group_id):
        solo = groups.check_solo_body(self.group, _keys(request), groups.SOLO_RULE_SPLIT_KEYS)
        data = sz.RuleCreateSerializer(data=request.data, context={"solo": solo is not None})
        data.is_valid(raise_exception=True)
        fields = _rule_fields(self.group, data.validated_data, self.household)
        suggestion = fields.pop("from_suggestion", None)
        tracked_id = fields.pop("from_tracked", None)
        if solo is not None:
            fields.update(payer=solo, split_type=SplitType.PERSONAL, split_params={})
        if suggestion is None and tracked_id is None:
            rule = recurring.create_rule(self.group, **fields)
        else:
            rule = tracked.create_rule_from(
                self.group,
                fields,
                subscriptions.active_rules([self.group.id], today()),
                today(),
                suggestion=suggestion,
                tracked_id=tracked_id,
            )
        return Response(sz.RuleOutSerializer(rule).data, status=201)


class FoundSubscriptionsView(GroupScopedView):
    """Payments that repeat (066): suggestions, tracked ones and "Not recurring"."""

    @extend_schema(responses=sz.FoundSubscriptionsSerializer)
    def get(self, request, group_id):
        rules = subscriptions.active_rules([self.group.id], today())
        found = tracked.report(self.group, rules, today())
        return Response(sz.FoundSubscriptionsSerializer(found).data)

    @extend_schema(
        request=sz.SubscriptionAnswerWriteSerializer,
        responses={201: sz.DismissedPaymentSerializer},
    )
    def post(self, request, group_id):
        data = sz.SubscriptionAnswerWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        rules = subscriptions.active_rules([self.group.id], today())
        made = tracked.answer(self.group, d["expense"], d["action"], rules, today())
        return Response(sz.DismissedPaymentSerializer(made).data, status=201)


class SubscriptionAnswerView(GroupScopedView):
    @extend_schema(responses={204: None})
    def delete(self, request, group_id, did):
        """ "Suggest again": forgets a "Not recurring" answer."""
        tracked.suggest_again(self.group, did)
        return Response(status=204)


class StopTrackingView(GroupScopedView):
    @extend_schema(request=None, responses=sz.DismissedPaymentSerializer)
    def post(self, request, group_id, aid):
        made = tracked.stop_tracking(self.group, aid)
        return Response(sz.DismissedPaymentSerializer(made).data)


class RuleDetailView(RecurringScopedView):
    @extend_schema(request=sz.RuleWriteSerializer, responses=sz.RuleOutSerializer)
    def patch(self, request, group_id, rid):
        rule = self.rule(rid)
        groups.check_solo_body(self.group, _keys(request), groups.SOLO_RULE_SPLIT_KEYS)
        data = sz.RuleWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        fields = _rule_fields(self.group, data.validated_data, self.household, rule.category_id)
        recurring.update_rule(rule, today=today(), **fields)
        # A fresh read: generate_due may have moved next_date since this request loaded the rule.
        rule.refresh_from_db()
        return Response(sz.RuleOutSerializer(rule).data)

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, rid):
        recurring.delete_rule(self.rule(rid))
        return Response(status=204)


class RuleActionView(RecurringScopedView):
    action = ""

    @extend_schema(request=None, responses=sz.RuleOutSerializer)
    def post(self, request, group_id, rid):
        rule = self.rule(rid)
        if self.action == "pause":
            recurring.pause_rule(rule)
        elif self.action == "resume":
            recurring.resume_rule(rule, today())
        else:
            recurring.skip_next(rule)
        rule.refresh_from_db()
        return Response(sz.RuleOutSerializer(rule).data)


class RecurringStatusView(GroupScopedView):
    @extend_schema(responses=sz.RecurringStatusSerializer)
    def get(self, request, group_id):
        return Response({"last_run_at": recurring.job_status("run_daily")})


class UpcomingPaymentsView(GroupScopedView):
    """The next 30 days of known payments, whole amounts (080)."""

    @extend_schema(responses=sz.UpcomingPaymentsSerializer)
    def get(self, request, group_id):
        found = look_ahead.upcoming(self.group, self.me, today())
        return Response(sz.UpcomingPaymentsSerializer(found).data)


class PauseView(RuleActionView):
    action = "pause"


class ResumeView(RuleActionView):
    action = "resume"


class SkipView(RuleActionView):
    action = "skip"


_ANALYTICS_PARAMS = [
    OpenApiParameter("from", datetime.date, description="default: first day of this month"),
    OpenApiParameter("to", datetime.date, description="default: last day of this month"),
    OpenApiParameter("level", int, enum=[1, 2], description="category level, default 1"),
]


def _analytics_dates(params) -> tuple[datetime.date, datetime.date]:
    default_from, default_to = analytics_report.default_range(today())
    return (
        params_.date_param(params, "from", default=default_from),
        params_.date_param(params, "to", default=default_to),
    )


def _analytics_category(params) -> int | None:
    return params_.int_param(params, "category", min_value=0, code="invalid_category")


_INSIGHT_PARAMS = [
    OpenApiParameter(
        "compare",
        str,
        enum=["prev", "last_year"],
        description="by=category over a whole month or year only",
    ),
    OpenApiParameter("category", int, description="a level-1 category id: that category only"),
]


_LENS_PARAMS = [
    OpenApiParameter(
        "person",
        int,
        description="one person's figures (063): a member id in a group, a profile id in Home",
    ),
    OpenApiParameter(
        "measure", str, enum=list(MEASURES), description="spent = own shares (default); paid"
    ),
    _KIND_PARAM,
]


def _lens(params, *, home: bool) -> Lens:
    person = params_.int_param(params, "person", min_value=0, code="invalid_member")
    measure = params_.choice_param(params, "measure", MEASURES, default="spent")
    who = {"profile": person} if home else {"member": person}
    return Lens(**who, measure=measure, kind=_kind(params))  # type: ignore[arg-type]


def _analytics_level(params) -> int:
    level = params_.choice_param(params, "level", ("1", "2"), default="1", code="invalid_level")
    return int(level)


def _home_group(request) -> Group:
    """Home analytics are a profile's; a guest session has none (401), a profile may lack Home."""
    profile = require_profile(request)
    if profile.main_group_id is None:
        raise LedgerError("not_found")
    return profile.main_group


class GroupAnalyticsView(GroupScopedView):
    @extend_schema(
        parameters=[
            *_ANALYTICS_PARAMS,
            *_INSIGHT_PARAMS,
            *_LENS_PARAMS,
            OpenApiParameter(
                "by",
                str,
                enum=list(analytics_report.BY),
                description="default: category; by=day ignores from/to (the whole span)",
            ),
        ],
        responses=sz.AnalyticsSerializer,
    )
    def get(self, request, group_id):
        params = request.query_params
        date_from, date_to = _analytics_dates(params)
        report = analytics_report.group_report(
            self.group,
            date_from,
            date_to,
            params.get("by", "category"),
            _analytics_level(params),
            compare=params.get("compare"),
            category=_analytics_category(params),
            today=today(),
            lens=_lens(params, home=False),
        )
        return Response(sz.AnalyticsSerializer(report).data)


class HomeAnalyticsView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[
            *_ANALYTICS_PARAMS,
            OpenApiParameter(
                "by", str, enum=list(analytics_report.HOME_BY), description="default: category"
            ),
            OpenApiParameter("trips", str, enum=["lines", "spread"], description="default: lines"),
            *_INSIGHT_PARAMS,
            *_LENS_PARAMS,
        ],
        responses=sz.AnalyticsSerializer,
    )
    def get(self, request):
        main_group = _home_group(request)
        params = request.query_params
        date_from, date_to = _analytics_dates(params)
        report = analytics_report.home_report(
            main_group,
            date_from,
            date_to,
            params.get("by", "category"),
            params.get("trips", "lines"),
            _analytics_level(params),
            compare=params.get("compare"),
            category=_analytics_category(params),
            today=today(),
            viewer=require_profile(request),
            lens=_lens(params, home=True),
        )
        return Response(sz.AnalyticsSerializer(report).data)


class GroupLookAheadView(GroupScopedView):
    """The running month of this group: spent, still to come, expected end (080)."""

    @extend_schema(parameters=_LENS_PARAMS, responses=sz.LookAheadSerializer)
    def get(self, request, group_id):
        lens = _lens(request.query_params, home=False)
        analytics_report.check_person(self.group, lens)
        scope = Scope(self.group, home=False, lens=lens)
        found = look_ahead.report(scope, today(), self.me)
        return Response(sz.LookAheadSerializer(found).data)


class HomeLookAheadView(CsrfProtectedAPIView):
    """The running month of the caller's Home (080)."""

    @extend_schema(parameters=_LENS_PARAMS, responses=sz.LookAheadSerializer)
    def get(self, request):
        main_group = _home_group(request)
        lens = _lens(request.query_params, home=True)
        analytics_report.check_person(main_group, lens)
        scope = Scope(main_group, home=True, viewer=require_profile(request), lens=lens)
        found = look_ahead.report(scope, today(), None)
        return Response(sz.LookAheadSerializer(found).data)


class HomeTripAnalyticsView(CsrfProtectedAPIView):
    @extend_schema(
        parameters=[
            *_ANALYTICS_PARAMS,
            *_LENS_PARAMS,
            OpenApiParameter(
                "by",
                str,
                enum=list(analytics_report.TRIP_BY),
                description="default: member_category",
            ),
        ],
        responses=sz.AnalyticsSerializer,
    )
    def get(self, request, group_id):
        main_group = _home_group(request)
        params = request.query_params
        date_from, date_to = _analytics_dates(params)
        level = _analytics_level(params)
        by = params.get("by", "member_category")
        trip = Group.objects.filter(pk=group_id).first()
        if trip is None:
            raise LedgerError("not_found")
        try:
            report = analytics_report.trip_report(
                main_group,
                trip,
                date_from,
                date_to,
                level,
                by,
                viewer=require_profile(request),
                lens=_lens(params, home=True),
            )
        except LedgerError as exc:
            if exc.code == "trip_not_linked":
                # Same 404 as a missing group: the route must not reveal other groups.
                raise LedgerError("not_found") from exc
            raise
        return Response(sz.AnalyticsSerializer(report).data)


_PEOPLE_PARAMS = [
    *_ANALYTICS_PARAMS[:2],
    _KIND_PARAM,
    OpenApiParameter("category", int, description="a level-1 id: its level-2 children"),
    OpenApiParameter("a", int, description="first of the two people compared"),
    OpenApiParameter("b", int, description="second of the two people compared"),
]


def _people_params(params) -> dict:
    return {
        "kind": _kind(params),
        "category": _analytics_category(params),
        "a": params_.int_param(params, "a", min_value=0, code="invalid_member"),
        "b": params_.int_param(params, "b", min_value=0, code="invalid_member"),
    }


class GroupPeopleView(GroupScopedView):
    """Compare people (063) in one group; guests included, like its analytics."""

    @extend_schema(parameters=_PEOPLE_PARAMS, responses=sz.PeopleReportSerializer)
    def get(self, request, group_id):
        params = request.query_params
        report = people.people_report(
            self.group,
            *_analytics_dates(params),
            viewer=profile_of(request),
            me=self.me.id,
            in_home=False,
            **_people_params(params),
        )
        return Response(sz.PeopleReportSerializer(report).data)


class HomePeopleView(CsrfProtectedAPIView):
    """Compare the household in the viewer's Home (063); people are profile ids."""

    @extend_schema(parameters=_PEOPLE_PARAMS, responses=sz.PeopleReportSerializer)
    def get(self, request):
        main_group = _home_group(request)
        profile = require_profile(request)
        params = request.query_params
        report = people.people_report(
            main_group,
            *_analytics_dates(params),
            viewer=profile,
            me=profile.id,
            in_home=True,
            **_people_params(params),
        )
        return Response(sz.PeopleReportSerializer(report).data)


_YEAR_PARAMS = [
    OpenApiParameter("year", int, description="default: the newest year with data"),
    _LENS_PARAMS[0],
]


def _year_params(params) -> dict:
    now = today()
    return {
        "year": params_.int_param(
            params, "year", min_value=1900, max_value=now.year, code="invalid_year"
        ),
        "person": params_.int_param(params, "person", min_value=0, code="invalid_member"),
        "today": now,
    }


class GroupYearReviewView(GroupScopedView):
    """Year in review (065) of one group whose expenses span more than 60 days."""

    @extend_schema(parameters=_YEAR_PARAMS, responses=sz.YearReviewSerializer)
    def get(self, request, group_id):
        report = year_review.year_review(
            self.group,
            in_home=False,
            viewer=profile_of(request),
            **_year_params(request.query_params),
        )
        return Response(sz.YearReviewSerializer(report).data)


class HomeYearReviewView(CsrfProtectedAPIView):
    """Year in review (065) of the viewer's Home."""

    @extend_schema(parameters=_YEAR_PARAMS, responses=sz.YearReviewSerializer)
    def get(self, request):
        report = year_review.year_review(
            _home_group(request),
            in_home=True,
            viewer=require_profile(request),
            **_year_params(request.query_params),
        )
        return Response(sz.YearReviewSerializer(report).data)


def _home_filters(
    request, main_group: Group, *, paged: bool = True
) -> tuple[search.ExpenseFilters, int, str]:
    filters, page, sort = _filters(request, search.HOME_SORTS, home=True, paged=paged)
    for name in ("payer", "share_of"):
        who = getattr(filters, name)
        if who is not None and not Member.objects.filter(group=main_group, profile_id=who).exists():
            raise LedgerError("invalid_member", f"{name}={who}: not a profile of this Home")
    return filters, page, sort


class HomeExpenseListView(CsrfProtectedAPIView):
    """Search across Home and its linked trips (032); a guest is 401, no Home is 404."""

    @extend_schema(
        parameters=[
            *_LIST_PARAMS,
            _sort_param(search.HOME_SORTS),
            OpenApiParameter("payer", int, description="a profile of this Home who paid"),
            OpenApiParameter("share_of", int, description="a profile with a share > 0 (063)"),
            OpenApiParameter("group", int, description="one group counted in this Home (063)"),
            OpenApiParameter(
                "our_paid", int, enum=[0, 1], description="1: paid by the household (063)"
            ),
        ],
        responses=sz.HomeExpensePageSerializer,
    )
    def get(self, request):
        main_group = _home_group(request)
        filters, page, sort = _home_filters(request, main_group)
        found = search.home_search(
            main_group, filters, page, PAGE_SIZE, _with_rows, sort, viewer=require_profile(request)
        )
        context = {"group_names": found.group_names, "home_cents": found.home_cents}
        return Response(
            {
                "currency": found.currency,
                "count": found.count,
                "page": found.page,
                "month_totals": found.month_totals,
                "summary": vars(found.summary),
                "results": sz.HomeExpenseOutSerializer(found.rows, many=True, context=context).data,
            }
        )


class BudgetScopedView(GroupScopedView):
    """Budgets live on a main group; only a profile whose Home this is may read or change them.

    A guest session is 401 (`require_profile`); any other group answers 404, the same as Home
    analytics for a profile without Home.
    """

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.profile = require_profile(request)
        if self.profile.main_group_id != self.group.id:
            raise LedgerError("not_found")

    def category(self, category_id: int) -> Category:
        category = Category.objects.filter(pk=category_id).first()
        if category is None:
            raise LedgerError("invalid_category", "unknown category")
        categories.require_usable(self.household, category)
        return category

    def row(self, budget: Budget) -> dict:
        return next(r for r in _budget_rows(self.group, self.profile) if r["id"] == budget.id)


def _budget_row(item: budgets.PeriodBudget, names: dict[int, str], viewer: Profile) -> dict:
    b = item.budget
    return {
        "id": b.id,
        "category": b.category_id,
        "category_label": budgets.label(b.category),
        "level": 2 if b.category.parent_id else 1,
        "amount_cents": item.limit_cents,
        "period": b.period,
        "person_id": b.owner_id,
        "person_name": names.get(b.owner_id) if b.owner_id else None,
        "mine": b.owner_id == viewer.id,
        "visible_to_others": b.visible_to_others,
        "carry_over": item.carry_over,
    }


def _budget_rows(group: Group, viewer: Profile) -> list[dict]:
    items = budgets.live_budgets(budgets.visible(group, viewer), today())
    names = budgets.names(group, items)
    rows = [_budget_row(item, names, viewer) for item in items]
    return sorted(rows, key=lambda r: (r["category_label"], r["id"]))


class BudgetListView(BudgetScopedView):
    @extend_schema(responses=sz.BudgetOutSerializer(many=True))
    def get(self, request, group_id):
        rows = _budget_rows(self.group, self.profile)
        return Response(sz.BudgetOutSerializer(rows, many=True).data)

    @extend_schema(request=sz.BudgetWriteSerializer, responses={201: sz.BudgetOutSerializer})
    def post(self, request, group_id):
        body = sz.BudgetWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        budget = budgets.create_budget(
            self.group,
            self.category(d["category"]),
            d["amount_cents"],
            self.profile,
            today(),
            period=d["period"],
            personal=d["person"] == "me",
            carry_over=d["carry_over"],
            visible_to_others=d.get("visible_to_others"),
        )
        return Response(sz.BudgetOutSerializer(self.row(budget)).data, status=201)


class BudgetDetailView(BudgetScopedView):
    @extend_schema(request=sz.BudgetUpdateSerializer, responses=sz.BudgetOutSerializer)
    def patch(self, request, group_id, bid):
        budget = budgets.find(self.group, self.profile, bid)
        body = sz.BudgetUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = dict(body.validated_data)
        if not d:
            raise LedgerError("invalid_request", "nothing to change")
        budgets.update_budget(budget, d.pop("amount_cents", None), today(), **d)
        return Response(sz.BudgetOutSerializer(self.row(budget)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, bid):
        budgets.delete_budget(budgets.find(self.group, self.profile, bid))
        return Response(status=204)


class BudgetStatusView(BudgetScopedView):
    @extend_schema(
        parameters=[
            OpenApiParameter("month", str, description="YYYY-MM; default this month"),
            OpenApiParameter("year", int, description="only the yearly budgets of that year"),
        ],
        responses=sz.BudgetStatusSerializer,
    )
    def get(self, request, group_id):
        query = request.query_params
        year = params_.int_param(query, "year", min_value=1900, max_value=2999)
        if year is not None and "month" in query:
            raise LedgerError("invalid_parameter", "month or year, not both")
        month = None
        if year is None:
            month = params_.month_param(query, default=today().replace(day=1))
            year = month.year
            rows = budgets.budget_status(
                self.group, month, today(), viewer=self.profile, ahead=True
            )
        else:
            rows = budgets.year_status(self.group, year, today(), viewer=self.profile)
        body = {
            "currency": self.group.currency,
            "month": f"{month.year:04d}-{month.month:02d}" if month else None,
            "year": year,
            "rows": [r.__dict__ for r in rows],
        }
        return Response(sz.BudgetStatusSerializer(body).data)


class BudgetSuggestionView(BudgetScopedView):
    @extend_schema(
        parameters=[
            OpenApiParameter("category", int, required=True),
            OpenApiParameter("person", str, enum=["group", "me"], description="default group"),
            OpenApiParameter(
                "period", str, enum=BudgetPeriod.values, description="default monthly"
            ),
        ],
        responses=sz.BudgetSuggestionSerializer,
    )
    def get(self, request, group_id):
        query = request.query_params
        category = params_.int_param(query, "category", min_value=0)
        if category is None:
            raise LedgerError("invalid_parameter", "category: required")
        person = params_.choice_param(query, "person", ("group", "me"), default="group")
        period = params_.choice_param(
            query, "period", tuple(BudgetPeriod.values), default=BudgetPeriod.MONTHLY
        )
        found = budgets.suggest(
            self.group,
            self.category(category),
            self.profile,
            today(),
            personal=person == "me",
            period=period,
        )
        body = {
            "currency": self.group.currency,
            "months": [{"month": f"{m:%Y-%m}", "cents": c} for m, c in found.months],
            "average_cents": found.average_cents,
            "suggested_cents": found.suggested_cents,
        }
        return Response(sz.BudgetSuggestionSerializer(body).data)
