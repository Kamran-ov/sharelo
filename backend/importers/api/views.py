import json
from collections import Counter

from django.db.models import Count, F
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from accounts.api.csrf import CsrfProtectedAPIView
from importers.api import serializers as sz
from importers.banks import drafts, formats, own_names, review, shop_rules, sniff, staging
from importers.banks.common import normalise_header
from importers.models import (
    BankDirection,
    BankFormat,
    BankRowStatus,
    BankSource,
    BankUpload,
    OwnAccountName,
    PendingBankRow,
    ShopRule,
)
from importers.splitwise import csv_import, rates_needed
from importers.splitwise.csv_mapper import CsvExpense, CsvPayment, CsvSkipped, CsvUnassigned
from ledger.api.access import GroupScopedView, require_profile
from ledger.api.presets import to_service_preset
from ledger.errors import LedgerError
from ledger.models import Category, ImportBatch, Member, MerchantMemory
from ledger.services import categories as category_rules
from ledger.services import groups, merchants
from sharelo import params as params_


def _rows(batch: ImportBatch):
    return PendingBankRow.objects.filter(import_batch=batch).order_by("date", "id")


class BankImportListView(GroupScopedView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.BankUploadSerializer},
        responses={201: sz.BankUploadResultSerializer},
    )
    def post(self, request, group_id):
        upload = request.FILES.get("file")
        if upload is None:
            raise LedgerError("invalid_request", "send the file as the multipart field 'file'")
        # A guest session has no formats: 401 like the Splitwise CSV import (plan said 403).
        require_profile(request)
        if upload.size > staging.MAX_BYTES:
            staging.read_upload(upload)  # the one size refusal, before anything else
        if not request.data.get("format"):
            raise LedgerError("format_required", "choose one of your bank formats first")
        form = sz.BankUploadSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        fmt = _my_format(request, form.validated_data["format"])
        from_date = form.validated_data.get("from_date")
        result = staging.stage_bank_file(self.group, self.me, fmt, upload, from_date)
        body = {
            "batch": result.batch,
            "rows": _rows(result.batch),
            "format": formats.format_ref(result.format),
            "created": result.created,
            "duplicate": result.duplicate,
            "ignored": result.ignored,
            "skipped": result.skipped,
            "before_start": result.before_start,
            "joined_earlier": result.joined_earlier,
            "always_skipped": result.always_skipped,
        }
        return Response(sz.BankUploadResultSerializer(body).data, status=201)


class BankImportDetailView(GroupScopedView):
    @extend_schema(responses=sz.BankImportSerializer)
    def get(self, request, group_id, batch_id):
        batch = ImportBatch.objects.filter(
            pk=batch_id, group=self.group, source__in=BankSource.values
        ).first()
        if batch is None:
            raise LedgerError("not_found")
        rows = list(_rows(batch))
        # A statement is personal: only its uploader reads it. A batch without rows carries no
        # bank data, so its counts are visible to any member.
        if rows and rows[0].uploaded_by_id != self.me.id:
            raise LedgerError("not_found")
        return Response(sz.BankImportSerializer({"batch": batch, "rows": rows}).data)


def _category(category_id: int, household: int | None, keep: int | None = None) -> Category:
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        raise LedgerError("not_found")
    # 058: only a category of the writer's household (or the one the rule already has).
    category_rules.require_usable(household, category, keep=keep)
    return category


REVIEW_STATES = ("to_review", "suggested", "possibly_added", "done", "skipped")
DONE = (BankRowStatus.SHARED, BankRowStatus.PERSONAL, BankRowStatus.LINKED)


def _totals(rows, suggestions: dict | None = None) -> list[dict]:
    """Per currency; a merged payment (061) counts once, as its original (or group) amount."""
    cents: Counter[str] = Counter()
    for r in rows:
        hint = (suggestions or {}).get(r.id)
        if hint is not None and hint.parts:
            if hint.merged is None:
                for p in hint.parts:
                    cents[p.currency] += p.amount_cents
                continue
            amount, currency = hint.merged.shown or (hint.merged.amount_cents, r.group.currency)
            cents[currency] += amount
            continue
        cents[r.currency] += r.amount_cents
    return [{"currency": c, "cents": n} for c, n in sorted(cents.items())]


def _created_totals(created) -> list[dict]:
    """What a bulk decision added, per original currency. The expense's original is the row's
    amount and currency for a single row, and the payment's for a merged one (061)."""
    cents: Counter[str] = Counter()
    for d in created:
        cents[d.expense.original_currency] += d.expense.original_amount_cents
    return [{"currency": c, "cents": n} for c, n in sorted(cents.items())]


def _last_upload(group, member) -> dict | None:
    upload = (
        BankUpload.objects.filter(group=group, uploaded_by=member)
        .select_related("batch")
        .order_by("-id")
        .first()
    )
    if upload is None:
        return None
    return {
        "batch": upload.batch_id,
        "label": upload.batch.label,
        "uploaded_at": upload.batch.started_at,
        "skipped": upload.skipped,
        "joined_earlier": upload.joined_earlier,
        "always_skipped": upload.always_skipped,
    }


class ReviewListView(GroupScopedView):
    @extend_schema(
        parameters=[OpenApiParameter("state", str, enum=list(REVIEW_STATES))],
        responses=sz.ReviewListSerializer,
    )
    def get(self, request, group_id):
        state = params_.choice_param(
            request.query_params, "state", REVIEW_STATES, default="to_review"
        )
        mine = PendingBankRow.objects.filter(group=self.group, uploaded_by=self.me)
        pending = list(mine.filter(status=BankRowStatus.PENDING).order_by("date", "id"))
        for r in pending:
            r.group, r.uploaded_by = self.group, self.me
        # One suggestion pass over every pending row: the three pending chips and the bulk
        # summary all read it, so their counts cannot disagree with the lists.
        suggestions = review.suggest_many(self.group, pending)
        # Parts 2..N of a merged payment (061) are shown and counted through their lead.
        pending = [r for r in pending if r.id in suggestions]
        suggested = [r for r in pending if suggestions[r.id].bulk_eligible]
        # "Possibly added" = anything to check before adding: typed by hand (040) or uploaded
        # before (041).
        flagged = [
            r
            for r in pending
            if suggestions[r.id].possibly_recorded is not None
            or suggestions[r.id].possibly_reimported is not None
        ]
        # A merged payment's later parts share their lead's decision (061): counted once.
        lead_only = mine.exclude(merged=True, payment_part__gt=1)
        by_status = dict(lead_only.values_list("status").annotate(n=Count("id")))
        if state == "to_review":
            rows = pending
        elif state == "suggested":
            rows = suggested
        elif state == "possibly_added":
            rows = flagged
        else:
            decided = lead_only.filter(
                status__in=DONE if state == "done" else [BankRowStatus.SKIPPED]
            )
            rows = list(
                decided.select_related("expense__category").order_by(
                    F("decided_at").desc(nulls_last=True), "-id"
                )
            )
        # A solo group (036) never shares, so there is no Shared split to show.
        splits = (
            {}
            if groups.is_solo(self.group)
            else review.shared_splits_for_group(
                self.group, self.me.id, review.leaf_categories(self.household)
            )
        )
        return Response(
            {
                "rows": sz.ReviewRowSerializer(
                    rows,
                    many=True,
                    context={
                        "suggestions": suggestions,
                        "pickable": drafts.pickable_ids(self.household),
                        "solo": groups.is_solo(self.group),
                    },
                ).data,
                "counts": {
                    "to_review": len(pending),
                    "suggested": len(suggested),
                    "possibly_added": len(flagged),
                    "done": sum(by_status.get(s, 0) for s in DONE),
                    "skipped": by_status.get(BankRowStatus.SKIPPED, 0),
                },
                "bulk": {"count": len(suggested), "totals": _totals(suggested, suggestions)},
                "last_upload": _last_upload(self.group, self.me),
                "category_splits": {
                    str(cid): {"preset": p, "params": params} for cid, (p, params) in splits.items()
                },
            }
        )


class ReviewRowView(GroupScopedView):
    def row(self, rid: int) -> PendingBankRow:
        row = (
            PendingBankRow.objects.filter(pk=rid, group=self.group, uploaded_by=self.me)
            .select_related("group", "uploaded_by", "import_batch")
            .first()
        )
        if row is None:
            raise LedgerError("not_found")
        return row


class ResolveView(ReviewRowView):
    @extend_schema(request=sz.ResolveSerializer, responses=sz.ResolvedSerializer)
    def post(self, request, group_id, row_id):
        row = self.row(row_id)
        data = sz.ResolveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        body = data.validated_data
        category = _category(body["category"], self.household) if "category" in body else None
        preset, params = body.get("preset"), body.get("params")
        if preset is not None:
            member_ids = sorted(self.group.members.values_list("id", flat=True))
            preset, params = to_service_preset(preset, params, row.uploaded_by_id, member_ids)
        done = review.resolve_row(
            row,
            self.me,
            body["decision"],
            category=category,
            preset=preset,
            params=params,
            remember=body["remember"],
            description=body.get("description"),
        )
        return Response(
            sz.ResolvedSerializer(
                {
                    "row": done.row,
                    "expense": done.expense.id if done.expense else None,
                    "rule": done.rule.id if done.rule else None,
                }
            ).data
        )


class UndoView(ReviewRowView):
    @extend_schema(request=None, responses=sz.PendingBankRowSerializer)
    def post(self, request, group_id, row_id):
        row = review.undo_row(self.row(row_id), self.me)
        return Response(sz.PendingBankRowSerializer(row).data)


class SplitView(ReviewRowView):
    """Show a payment paid from several balances as its parts (061)."""

    @extend_schema(request=None, responses=sz.PendingBankRowSerializer(many=True))
    def post(self, request, group_id, row_id):
        parts = review.split_payment(self.row(row_id), self.me)
        return Response(sz.PendingBankRowSerializer(parts, many=True).data)


class MergeView(ReviewRowView):
    """Undo a Split (061)."""

    @extend_schema(request=None, responses=sz.PendingBankRowSerializer(many=True))
    def post(self, request, group_id, row_id):
        parts = review.merge_payment(self.row(row_id), self.me)
        return Response(sz.PendingBankRowSerializer(parts, many=True).data)


class LinkTargetsView(ReviewRowView):
    """Expenses a money-in row may be linked to (060): the same rule `link_row` checks."""

    @extend_schema(responses=sz.RefundTargetSerializer(many=True))
    def get(self, request, group_id, row_id):
        row = self.row(row_id)
        if row.direction != BankDirection.IN:
            return Response([])
        rows = review.refund_targets(row).order_by("-date", "-id")[:100]
        return Response(
            sz.RefundTargetSerializer(
                [
                    {
                        "id": e.id,
                        "description": e.description,
                        "date": e.date,
                        "amount_cents": e.amount_cents,
                        "currency": e.currency,
                    }
                    for e in rows
                ],
                many=True,
            ).data
        )


class LinkView(ReviewRowView):
    @extend_schema(request=sz.BankLinkSerializer, responses=sz.ResolvedSerializer)
    def post(self, request, group_id, row_id):
        row = self.row(row_id)
        data = sz.BankLinkSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        done = review.link_row(row, self.me, data.validated_data["expense"])
        return Response(
            sz.ResolvedSerializer({"row": done.row, "expense": done.expense.id, "rule": None}).data
        )


class DraftsView(GroupScopedView):
    """My unsaved review choices (064): only the changed fields, per row."""

    @extend_schema(request=sz.DraftsSerializer, responses=sz.DraftsResultSerializer)
    def post(self, request, group_id):
        data = sz.DraftsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        items = data.validated_data["items"]
        categories: dict[int, Category] = {}
        for item in items:
            if item.get("category") is not None:
                cid = item["category"]
                if cid not in categories:
                    categories[cid] = _category(cid, self.household)
                    shop_rules.check_category(categories[cid])
                item["category"] = categories[cid]
        result = drafts.save_drafts(self.group, self.me, items)
        return Response(
            {
                "saved": result.saved,
                "refused": [{"row": r, "code": c, "detail": d} for r, c, d in result.refused],
            }
        )


class OwnAccountNameListView(CsrfProtectedAPIView):
    """My own names and account numbers as banks write them (064); nobody else reads them."""

    @extend_schema(responses=sz.OwnAccountNameSerializer(many=True))
    def get(self, request):
        rows = own_names.list_names(require_profile(request))
        return Response(sz.OwnAccountNameSerializer(rows, many=True).data)

    @extend_schema(
        request=sz.OwnAccountNameWriteSerializer, responses={201: sz.OwnAccountNameSerializer}
    )
    def post(self, request):
        profile = require_profile(request)
        data = sz.OwnAccountNameWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        name = own_names.add_name(profile, data.validated_data["text"])
        return Response(sz.OwnAccountNameSerializer(name).data, status=201)


class OwnAccountNameDetailView(CsrfProtectedAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, name_id):
        profile = require_profile(request)
        name = OwnAccountName.objects.filter(pk=name_id, owner=profile).first()
        if name is None:
            raise LedgerError("not_found")
        own_names.remove_name(name)
        return Response(status=204)


class ResolveSuggestedView(GroupScopedView):
    """Bulk accept (040). No transaction here on purpose: each row commits on its own."""

    @extend_schema(request=sz.BulkResolveSerializer, responses=sz.BulkResultSerializer)
    def post(self, request, group_id):
        data = sz.BulkResolveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row_ids = data.validated_data.get("row_ids")
        result = review.resolve_many(self.group, self.me, row_ids)
        return Response(
            sz.BulkResultSerializer(
                {
                    "created": [{"row": d.row.id, "expense": d.expense.id} for d in result.created],
                    "refused": [
                        {"row": r.row_id, "code": r.code, "detail": r.detail}
                        for r in result.refused
                    ],
                    "totals": _created_totals(result.created),
                }
            ).data
        )


class ResolveChosenView(GroupScopedView):
    """Desktop review Import (053): the person's choice per row. Each row commits on its own,
    like resolve-suggested; flagged rows need `add_anyway` (re-checked under the row lock)."""

    @extend_schema(request=sz.ResolveChosenSerializer, responses=sz.ChosenResultSerializer)
    def post(self, request, group_id):
        data = sz.ResolveChosenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        member_ids = sorted(self.group.members.values_list("id", flat=True))
        categories: dict[int, Category] = {}
        items = []
        for item in data.validated_data["items"]:
            category = None
            if "category" in item:
                cid = item["category"]
                category = categories.get(cid) or _category(cid, self.household)
                categories[cid] = category
            preset, params = item.get("preset"), item.get("params")
            if preset is not None:
                preset, params = to_service_preset(preset, params, self.me.id, member_ids)
            items.append(
                review.Chosen(
                    row=item["row"],
                    decision=item["decision"],
                    category=category,
                    preset=preset,
                    params=params,
                    description=item.get("description"),
                    remember=item["remember"],
                    add_anyway=item["add_anyway"],
                )
            )
        result = review.resolve_chosen(self.group, self.me, items)
        return Response(
            sz.ChosenResultSerializer(
                {
                    "created": [{"row": d.row.id, "expense": d.expense.id} for d in result.created],
                    "refused": [
                        {"row": r.row_id, "code": r.code, "detail": r.detail}
                        for r in result.refused
                    ],
                    "skipped": [d.row.id for d in result.skipped],
                    "totals": _created_totals(result.created),
                }
            ).data
        )


def _rule_values(view: GroupScopedView, data: dict) -> dict:
    member_ids = sorted(view.group.members.values_list("id", flat=True))
    preset, params = to_service_preset(data["preset"], data.get("params"), view.me.id, member_ids)
    return {
        "match_text": data["match_text"],
        "category": _category(data["category"], view.household),
        "preset": preset,
        "params": params,
    }


class ShopRuleListView(GroupScopedView):
    @extend_schema(responses=sz.ShopRuleSerializer(many=True))
    def get(self, request, group_id):
        rules = ShopRule.objects.filter(group=self.group).select_related("category")
        return Response(sz.ShopRuleSerializer(rules.order_by("match_text", "id"), many=True).data)

    @extend_schema(request=sz.ShopRuleWriteSerializer, responses={201: sz.ShopRuleSerializer})
    def post(self, request, group_id):
        data = sz.ShopRuleWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = _rule_values(self, data.validated_data)
        rule = shop_rules.save_rule(self.group, self.me, **values)
        return Response(sz.ShopRuleSerializer(rule).data, status=201)


class ShopRuleDetailView(GroupScopedView):
    def rule(self, rid: int) -> ShopRule:
        rule = ShopRule.objects.filter(pk=rid, group=self.group).first()
        if rule is None:
            raise LedgerError("not_found")
        return rule

    @extend_schema(request=sz.ShopRuleWriteSerializer, responses=sz.ShopRuleSerializer)
    def patch(self, request, group_id, rule_id):
        rule = self.rule(rule_id)
        data = sz.ShopRuleWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        changes = dict(data.validated_data)
        if "category" in changes:
            changes["category"] = _category(
                changes["category"], self.household, keep=rule.category_id
            )
        member_ids = sorted(self.group.members.values_list("id", flat=True))
        rule = shop_rules.patch_rule(
            rule,
            self.me,
            changes,
            to_service=lambda preset, params: to_service_preset(
                preset, params, self.me.id, member_ids
            ),
        )
        rule.refresh_from_db()
        return Response(sz.ShopRuleSerializer(rule).data)

    @extend_schema(responses={204: None})
    def delete(self, request, group_id, rule_id):
        shop_rules.delete_rule(self.rule(rule_id))
        return Response(status=204)


class MerchantListView(GroupScopedView):
    """Learned shops of the group (030). `?text=` returns the one memory for that text's key."""

    @extend_schema(
        parameters=[OpenApiParameter("text", str)],
        responses=sz.MerchantMemorySerializer(many=True),
    )
    def get(self, request, group_id):
        query = sz.MerchantQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = MerchantMemory.objects.filter(group=self.group).select_related("category")
        if "text" in query.validated_data:
            rows = rows.filter(merchant_key=merchants.merchant_key(query.validated_data["text"]))
        rows = rows.order_by("-times_used", "merchant_key", "id")
        return Response(sz.MerchantMemorySerializer(rows, many=True).data)


class MerchantView(GroupScopedView):
    def memory(self, mid: int) -> MerchantMemory:
        memory = MerchantMemory.objects.filter(pk=mid, group=self.group).first()
        if memory is None:
            raise LedgerError("not_found")
        return memory


class MerchantDetailView(MerchantView):
    @extend_schema(responses={204: None})
    def delete(self, request, group_id, merchant_id):
        merchants.forget(self.memory(merchant_id))
        return Response(status=204)


class MerchantMakeRuleView(MerchantView):
    @extend_schema(request=None, responses={201: sz.ShopRuleSerializer})
    def post(self, request, group_id, merchant_id):
        rule = shop_rules.rule_from_memory(self.memory(merchant_id), self.me)
        return Response(sz.ShopRuleSerializer(rule).data, status=201)


# ---- Splitwise CSV import (035) ----

PREVIEW_ROWS = 20


def _json_object(request, field: str) -> dict | None:
    raw = request.data.get(field)
    if raw in (None, ""):
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise LedgerError("invalid_request", f"{field} must be a JSON object") from exc
    if not isinstance(value, dict):
        raise LedgerError("invalid_request", f"{field} must be a JSON object")
    return value


def _json_list(request, field: str) -> list | None:
    raw = request.data.get(field)
    if raw in (None, ""):
        return None
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise LedgerError("invalid_manual_rate", f"{field} must be a JSON list") from exc
    if not isinstance(value, list):
        raise LedgerError("invalid_manual_rate", f"{field} must be a JSON list")
    return value


def _csv_request(request) -> dict:
    upload = request.FILES.get("file")
    if upload is None:
        raise LedgerError("invalid_request", "send the CSV as the multipart field 'file'")
    people = _json_object(request, "people")
    personal = _json_object(request, "personal")
    markers = _json_object(request, "markers")
    date_order = request.data.get("date_order") or None
    if date_order not in (None, "dmy", "mdy"):
        raise LedgerError("invalid_request", "date_order is dmy or mdy")
    data, name = csv_import.read_upload(upload)
    accept = str(request.data.get("accept_deleted", "")).lower() in ("true", "1", "on")
    other = str(request.data.get("accept_other_route", "")).lower() in ("true", "1", "on")
    return {
        "accept_other_route": other,
        "data": data,
        "name": name,
        "people": people,
        "date_order": date_order,
        "accept_deleted": accept,
        "personal": personal,
        "markers": markers,
        "manual": rates_needed.parse_manual_rates(_json_list(request, "manual_rates")),
    }


def _shares(shares: dict[int, int], names: dict[int, str]) -> list[dict]:
    return [{"name": names.get(m, f"#{m}"), "cents": c} for m, c in sorted(shares.items())]


def _row_body(row, names: dict[int, str], gc: str) -> dict:
    mapped = row.row if isinstance(row, CsvSkipped) else row
    flags: list[str] = []
    body = {
        "line": row.line,
        "date": row.date,
        "description": row.description,
        "category": "",
        "amount_cents": getattr(row, "cost_cents", 0),
        "currency": row.currency,
        "original_amount_cents": None,
        "original_currency": None,
        "payers": [],
        "splits": [],
    }
    if isinstance(mapped, CsvUnassigned):
        body.update(
            kind="skipped", status="existing" if isinstance(row, CsvSkipped) else "unassigned"
        )
        body["category"] = mapped.category
        flags.append("personal")
    elif isinstance(row, CsvSkipped) and mapped is None:
        body.update(kind="skipped", status=row.reason)
        if row.reason == "personal_skipped":
            flags.append("personal")
    else:
        body["status"] = row.reason if isinstance(row, CsvSkipped) else "new"
        body["amount_cents"] = mapped.amount_cents
        body["currency"] = gc
        if mapped.adjustments:
            flags.append("adjusted")
        if mapped.currency != gc:
            flags.append("foreign")
            body["original_currency"] = mapped.currency
        if isinstance(mapped, CsvPayment):
            body.update(
                kind="payment",
                category="Payment",
                payers=_shares({mapped.from_member_id: mapped.amount_cents}, names),
                splits=_shares({mapped.to_member_id: mapped.amount_cents}, names),
            )
        else:
            body.update(
                kind="expense",
                category=mapped.category_name,
                payers=_shares(mapped.payers, names),
                splits=_shares(mapped.splits, names),
                original_amount_cents=mapped.original_amount_cents,
            )
            if mapped.unknown_category:
                flags.append("unknown_category")
            if mapped.personal_how:
                flags.append("personal")
    body["flags"] = flags
    return body


def _table_row(body: dict) -> dict:
    """A `_row_body` as a desktop table row (053): one derivation, so `rows` and `table` agree."""
    flags = body["flags"]
    if body["kind"] == "skipped" or body["status"] != "new":
        status, reason = "skipped", body["status"]
    elif body["kind"] == "payment":
        status, reason = "payment", None
    else:
        status, reason = ("personal" if "personal" in flags else "shared"), None
    return {
        "ref": str(body["line"]),
        "date": body["date"],
        "description": body["description"],
        "category": body["category"],
        "amount_cents": body["amount_cents"],
        "currency": body["currency"],
        "original_amount_cents": body["original_amount_cents"],
        "original_currency": body["original_currency"],
        "converted": "foreign" in flags,
        "status": status,
        "skip_reason": reason,
        "payers": body["payers"],
        "shares": body["splits"],
    }


def _preview_body(pre: csv_import.Preview, group) -> dict:
    file = pre.file
    dates = [r.date for r in file.rows]
    to_create = pre.to_create
    known = set(Member.objects.filter(group=group).values_list("id", flat=True))
    names = dict(pre.names)
    return {
        "file": {
            "rows": len(file.rows),
            "date_from": min(dates) if dates else None,
            "date_to": max(dates) if dates else None,
            "currencies": file.currencies,
            "decimal": file.decimal,
            "date_format": file.date_format,
            "date_ambiguous": file.date_ambiguous,
            "people": [vars(p) for p in pre.people],
        },
        "mapped": pre.mapped,
        "counts": {
            "expenses": sum(isinstance(r, CsvExpense) and not r.personal_how for r in to_create),
            "payments": sum(isinstance(r, CsvPayment) for r in to_create),
            "skipped": pre.skipped,
            "personal": pre.personal,
            "adjusted": sum(bool(r.adjustments) for r in to_create),
            "foreign": sum(r.currency != group.currency for r in to_create),
            "unknown_categories": sum(
                bool(getattr(r, "unknown_category", None)) for r in to_create
            ),
        },
        "rows": [_row_body(r, names, group.currency) for r in pre.rows[:PREVIEW_ROWS]],
        "table": [_table_row(_row_body(r, names, group.currency)) for r in pre.rows],
        "balances": [
            {**vars(b), "member_id": b.member_id if b.member_id in known else None}
            for b in pre.balances
        ],
        "personal_rows": [{**vars(p), "ambiguous": list(p.ambiguous)} for p in pre.personal_rows],
        "only_ours": [vars(h) for h in pre.only_ours],
        "deleted_here": [vars(h) for h in pre.deleted_here],
        "errors": [{"line": ln, "code": c, "detail": d} for ln, c, d in pre.errors],
        "can_import": pre.can_import,
        "refusal_code": pre.refusal_code,
        "refusal": pre.refusal,
        "other_route_present": pre.other_route_present,
        "rates_missing": [m.data() for m in pre.rates_missing],
        "home_rates_missing": [m.data() for m in pre.home_rates_missing],
    }


class SplitwiseCsvPreviewView(GroupScopedView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.SplitwiseCsvRequestSerializer},
        responses={200: sz.SplitwiseCsvPreviewSerializer},
    )
    def post(self, request, group_id):
        profile = require_profile(request)
        args = _csv_request(request)
        if args["people"] is not None:
            csv_import.fill_rates(self.group, args["data"], args["date_order"])
        pre = csv_import.prepare(
            self.group,
            args["data"],
            people=args["people"],
            date_order=args["date_order"],
            accept_deleted=args["accept_deleted"],
            personal=args["personal"],
            markers=args["markers"],
            accept_other_route=args["accept_other_route"],
            manual=args["manual"],
            owner=profile,
        )
        return Response(sz.SplitwiseCsvPreviewSerializer(_preview_body(pre, self.group)).data)


class SplitwiseCsvImportView(GroupScopedView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.SplitwiseCsvRequestSerializer},
        responses={201: sz.SplitwiseCsvImportResultSerializer},
    )
    def post(self, request, group_id):
        require_profile(request)
        args = _csv_request(request)
        if args["people"] is None:
            raise LedgerError("unmapped_person", "match the people in the file first")
        csv_import.fill_rates(self.group, args["data"], args["date_order"])
        outcome = csv_import.import_file(
            self.group,
            self.me,
            args["data"],
            args["name"],
            people=args["people"],
            date_order=args["date_order"],
            accept_deleted=args["accept_deleted"],
            personal=args["personal"],
            markers=args["markers"],
            accept_other_route=args["accept_other_route"],
            manual=args["manual"],
        )
        body = {
            "batch_id": outcome.batch.pk,
            "created_expenses": outcome.created_expenses,
            "created_payments": outcome.created_payments,
            "skipped": outcome.skipped,
            "adjusted": outcome.adjusted,
            "created_personal": outcome.created_personal,
            "members_created": [
                {"id": m.pk, "display_name": m.display_name} for m in outcome.members_created
            ],
            "accounts_added": [
                {"id": m.pk, "display_name": m.display_name} for m in outcome.accounts_added
            ],
        }
        return Response(sz.SplitwiseCsvImportResultSerializer(body).data, status=201)


# --- Bank formats (042; the person's own at app level since 060, ADR 019) ---


def _upload_bytes(request) -> bytes:
    upload = request.FILES.get("file")
    if upload is None:
        raise LedgerError("invalid_request", "send the file as the multipart field 'file'")
    return staging.read_upload(upload)


def _mapping(text: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise LedgerError("mapping_invalid", "mapping must be JSON") from exc


def _my_formats(request):
    profile = require_profile(request)
    return BankFormat.objects.filter(owner=profile)


def _my_format(request, fid: int) -> BankFormat:
    """One of the caller's live formats; anyone else's id is the same 404 as a missing one."""
    fmt = _my_formats(request).filter(pk=fid).first()
    if fmt is None:
        raise LedgerError("not_found")
    return fmt


def _with_counts(qs):
    return qs.annotate(imports_count=Count("uploads"))


def _format_preview_body(result: formats.PreviewResult) -> dict:
    columns = result.file.columns
    rows = []
    for r in result.shown():
        row = r.row
        rows.append(
            {
                "line": r.line.number,
                "kind": r.kind,
                "skip_reason": r.skip_reason,
                "same_as": r.same_as,
                "payment_part": row.payment_part if row else None,
                "payment_parts": row.payment_parts if row else None,
                "date": row.date if row else None,
                "amount_cents": row.amount_cents if row else None,
                "currency": (row.currency or None) if row else None,
                "description": row.description if row else None,
                "merchant": row.merchant if row else None,
                "hints": [{"column": c, "value": v} for c, v in row.hints] if row else [],
                "errors": [
                    {
                        "column": formats.display_column(p.column, columns),
                        "value": p.value,
                        "code": p.code,
                    }
                    for p in r.problems
                ],
            }
        )
    return {
        "header_row": result.file.header_row,
        "columns": columns,
        "clean": result.clean,
        "counts": result.counts(),
        "skipped": result.skipped(),
        "totals": [{"currency": c, "cents": n} for c, n in result.cents_by_currency().items()],
        "file_errors": [{"code": c, "message": m} for c, m in result.preview.file_errors],
        "rows": rows,
    }


class BankFormatSniffView(CsrfProtectedAPIView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.BankSniffRequestSerializer},
        responses=sz.BankSniffSerializer,
    )
    def post(self, request):
        require_profile(request)
        data = _upload_bytes(request)
        form = sz.BankSniffRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        opts = form.validated_data
        against = _my_format(request, opts["format"]) if "format" in opts else None
        found = sniff.sniff(
            data,
            opts.get("encoding"),
            opts.get("delimiter"),
            opts.get("header_row"),
            opts.get("sheet"),
        )
        g = found.guesses
        cols = found.columns

        def show(name):
            return formats.display_column(name, cols)

        guesses = {
            "date_column": show(g.date_column),
            "date_format": g.date_format,
            "amount_mode": g.amount_mode,
            "amount_column": show(g.amount_column),
            "debit_column": show(g.debit_column),
            "credit_column": show(g.credit_column),
            "money_out": g.money_out,
            "decimal": g.decimal,
            "thousands": g.thousands,
            "description_columns": [show(c) for c in g.description_columns],
            "merchant_column": show(g.merchant_column),
            "reference_column": show(g.reference_column),
            "currency_column": show(g.currency_column),
            "direction_column": show(g.direction_column),
            "direction_out": list(g.direction_out),
            "direction_in": list(g.direction_in),
            "status_column": show(g.status_column),
            "status_keep": list(g.status_keep),
            "hint_columns": [show(c) for c in g.hint_columns],
            "fee_column": show(g.fee_column),
            "shop_amount_column": show(g.shop_amount_column),
            "shop_currency_column": show(g.shop_currency_column),
        }
        diff = None
        if against is not None:
            stored = {normalise_header(c) for c in against.columns}
            here = {normalise_header(c) for c in cols}
            diff = {
                "missing": [c for c in against.columns if normalise_header(c) not in here],
                "added": [c for c in cols if normalise_header(c) not in stored],
            }
        body = {
            "file_type": found.file_type,
            "sheets": found.sheets,
            "sheet": found.sheet,
            "encoding": found.encoding,
            "delimiter": found.delimiter,
            "header_row": found.header_row,
            "columns": [
                {
                    "name": c,
                    "key": normalise_header(c),
                    "values": found.values.get(normalise_header(c), []),
                    "distinct": found.distinct.get(normalise_header(c), 0),
                }
                for c in cols
            ],
            "guesses": guesses,
            "lines": [{"line": r.number, "cells": r.cells} for r in found.lines],
            "diff": diff,
        }
        return Response(sz.BankSniffSerializer(body).data)


class BankFormatPreviewView(CsrfProtectedAPIView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.BankPreviewRequestSerializer},
        responses=sz.BankPreviewSerializer,
    )
    def post(self, request):
        require_profile(request)
        data = _upload_bytes(request)
        form = sz.BankPreviewRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        opts = form.validated_data
        result = formats.preview_file(data, _mapping(opts["mapping"]), opts.get("header_row"))
        return Response(sz.BankPreviewSerializer(_format_preview_body(result)).data)


class BankFormatListView(CsrfProtectedAPIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses=sz.BankFormatSerializer(many=True))
    def get(self, request):
        rows = _with_counts(_my_formats(request)).order_by("name", "id")
        return Response(sz.BankFormatSerializer(rows, many=True).data)

    @extend_schema(
        request={"multipart/form-data": sz.FormatSaveRequestSerializer},
        responses={201: sz.BankFormatSerializer},
    )
    def post(self, request):
        profile = require_profile(request)
        data = _upload_bytes(request)
        form = sz.FormatSaveRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        opts = form.validated_data
        fmt = formats.create_format(
            profile, opts["name"], data, _mapping(opts["mapping"]), opts.get("header_row")
        )
        return Response(
            sz.BankFormatSerializer(_with_counts(_my_formats(request)).get(pk=fmt.pk)).data,
            status=201,
        )


class _BankFormatView(CsrfProtectedAPIView):
    def body(self, request, fid: int) -> dict:
        return sz.BankFormatSerializer(_with_counts(_my_formats(request)).get(pk=fid)).data


class BankFormatDetailView(_BankFormatView):
    @extend_schema(request=sz.BankFormatPatchSerializer, responses=sz.BankFormatSerializer)
    def patch(self, request, format_id):
        fmt = _my_format(request, format_id)
        form = sz.BankFormatPatchSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        opts = form.validated_data
        formats.update_format(fmt, opts.get("name"), opts.get("mapping"))
        return Response(self.body(request, format_id))

    @extend_schema(responses={204: None})
    def delete(self, request, format_id):
        formats.delete_format(_my_format(request, format_id))
        return Response(status=204)


class BankFormatRemapView(_BankFormatView):
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={"multipart/form-data": sz.FormatRemapRequestSerializer},
        responses=sz.BankFormatSerializer,
    )
    def post(self, request, format_id):
        fmt = _my_format(request, format_id)
        data = _upload_bytes(request)
        form = sz.FormatRemapRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        opts = form.validated_data
        formats.remap_format(
            fmt, data, _mapping(opts["mapping"]), opts.get("name"), opts.get("header_row")
        )
        return Response(self.body(request, format_id))
