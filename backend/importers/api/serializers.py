from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from importers.banks import drafts, shop_rules
from importers.models import BankFormat, OwnAccountName, PendingBankRow, ShopRule
from ledger.api.serializers import BoundedDate, StrictInt
from ledger.models import ImportBatch, MerchantMemory
from sharelo.params import INT_MAX


class BankBatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportBatch
        fields = [
            "id",
            "source",
            "label",
            "rows_seen",
            "rows_created",
            "rows_skipped",
            "started_at",
            "finished_at",
        ]


class PendingBankRowSerializer(serializers.ModelSerializer):
    class Meta:
        model = PendingBankRow
        # `raw` stays server-side: it is the whole bank line, kept for 021 and debugging.
        fields = [
            "id",
            "date",
            "amount_cents",
            "currency",
            "description",
            "merchant",
            "external_id",
            "direction",
            "status",
        ]


class BankImportSerializer(serializers.Serializer):
    batch = BankBatchSerializer()
    rows = PendingBankRowSerializer(many=True)


class FormatRefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class BankUploadResultSerializer(BankImportSerializer):
    format = FormatRefSerializer(help_text="the bank format that read the file (yours, 060)")
    created = serializers.IntegerField(help_text="new rows waiting in review")
    duplicate = serializers.IntegerField(
        help_text="rows this group already holds (same bank row id): nothing new was staged"
    )
    ignored = serializers.IntegerField(help_text="lines without a date and an amount")
    skipped = serializers.DictField(
        child=serializers.IntegerField(),
        help_text='reason -> lines: "money_in", "zero", "status:<VALUE>", "direction:<VALUE>", '
        '"identical_line", "column:<Column>: <VALUE>"',
    )
    before_start = serializers.IntegerField(
        help_text="rows dated before from_date: counted, not staged"
    )
    joined_earlier = serializers.IntegerField(
        help_text="another part of a payment staged before (061): staged as its own row"
    )
    always_skipped = serializers.IntegerField(
        help_text="rows an always-skip rule put straight into Skipped (064); not in created"
    )


class BankUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    # Multipart: the id arrives as text, so a bounded IntegerField (not StrictInt).
    format = serializers.IntegerField(
        min_value=1, max_value=INT_MAX, help_text="one of your bank formats (060)"
    )
    from_date = BoundedDate(
        required=False, help_text="rows dated before it are counted as before_start, not staged"
    )


class SuggestionSerializer(serializers.Serializer):
    category = serializers.IntegerField(source="category.id")
    category_name = serializers.CharField(source="category.name")
    decision = serializers.ChoiceField(choices=["shared", "personal", "skip"])
    skip_reason = serializers.SerializerMethodField(help_text="why Skip is suggested (064)")
    preset = serializers.CharField(help_text="the split the Shared button uses; never personal")
    params = serializers.DictField()
    basis = serializers.ChoiceField(choices=["rule", "history", "hint", "none"])
    rule = serializers.IntegerField(source="rule.id", allow_null=True, default=None)
    description = serializers.CharField(help_text="the remembered description, else the bank text")
    times_used = serializers.IntegerField(help_text="the shop's memory count; 0 when none")

    @extend_schema_field(
        serializers.ChoiceField(choices=["always_skip", "own_account"], allow_null=True)
    )
    def get_skip_reason(self, hint):
        return hint.skip_reason or None


class RowDraftSerializer(serializers.Serializer):
    """My unsaved choices on a row (064); null = as suggested."""

    include = serializers.BooleanField(allow_null=True)
    category = serializers.IntegerField(allow_null=True)
    description = serializers.CharField(allow_null=True, allow_blank=True)
    decision = serializers.ChoiceField(choices=["shared", "personal", "skip"], allow_null=True)
    remember = serializers.BooleanField(allow_null=True)


class SavedRuleSerializer(serializers.Serializer):
    """What is saved for the row's shop now (064)."""

    id = serializers.IntegerField()
    match_text = serializers.CharField()
    action = serializers.ChoiceField(choices=["add", "skip"])
    category = serializers.IntegerField(source="category_id", allow_null=True)
    category_name = serializers.CharField(source="category.name", allow_null=True)
    preset = serializers.CharField(allow_blank=True)
    params = serializers.DictField()
    exact = serializers.BooleanField(
        help_text="same text as the row's shop: Remember changes it; false: Remember adds a rule"
    )
    same_shop = serializers.BooleanField(help_text="same shop key: the other action would end it")
    outranks = serializers.BooleanField(
        help_text="it keeps deciding this shop even after Remember (a longer description rule)"
    )


class PossiblyRecordedSerializer(serializers.Serializer):
    expense = serializers.IntegerField(source="id")
    description = serializers.CharField()
    date = serializers.DateField()
    amount_cents = serializers.IntegerField(source="original_amount_cents")
    currency = serializers.CharField(source="original_currency")


class PossiblyReimportedSerializer(serializers.Serializer):
    row = serializers.IntegerField(source="id", help_text="the earlier bank row")
    description = serializers.CharField(allow_blank=True)
    date = serializers.DateField()
    status = serializers.CharField(help_text="what was decided on the earlier row")
    uploaded_on = serializers.SerializerMethodField(help_text="the earlier upload's day (Rome)")

    @extend_schema_field(serializers.DateField())
    def get_uploaded_on(self, row):
        return timezone.localtime(row.import_batch.started_at).date().isoformat()


class RowResultSerializer(serializers.Serializer):
    expense = serializers.IntegerField(allow_null=True)
    description = serializers.CharField(allow_blank=True)
    category_name = serializers.CharField(allow_blank=True)
    deleted = serializers.BooleanField(help_text="the expense was deleted since the decision")


class BankHintSerializer(serializers.Serializer):
    column = serializers.CharField()
    value = serializers.CharField()


class PaymentPartSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    part = serializers.IntegerField(source="payment_part")
    amount_cents = serializers.IntegerField(help_text="this balance's part, fee included")
    currency = serializers.CharField()
    shop_amount_cents = serializers.IntegerField(allow_null=True)
    shop_currency = serializers.CharField(allow_blank=True)


class PaymentSerializer(serializers.Serializer):
    """One payment paid from several balances (061, ADR 020)."""

    key = serializers.CharField()
    merged = serializers.BooleanField(
        help_text="true: this row stands for every part (listed in parts) and decides them all"
    )
    part = serializers.IntegerField(help_text="this row's part number")
    of = serializers.IntegerField(help_text="how many parts the payment has")
    parts = PaymentPartSerializer(many=True, help_text="every part when merged, else empty")
    amount_cents = serializers.IntegerField(
        allow_null=True,
        help_text="merged: the one expense's amount in the group currency; null when a part's "
        "currency has no rate on the date (Import then refuses no_rate)",
    )
    original_amount_cents = serializers.IntegerField(allow_null=True)
    original_currency = serializers.CharField(allow_null=True)


class LastUploadSerializer(serializers.Serializer):
    batch = serializers.IntegerField()
    label = serializers.CharField(allow_blank=True)
    uploaded_at = serializers.DateTimeField()
    skipped = serializers.DictField(child=serializers.IntegerField())
    joined_earlier = serializers.IntegerField()
    always_skipped = serializers.IntegerField()


class ReviewRowSerializer(serializers.ModelSerializer):
    hints = BankHintSerializer(many=True, read_only=True)
    new_values = BankHintSerializer(
        many=True, read_only=True, help_text="skip-column values the format never saw (064)"
    )
    draft = serializers.SerializerMethodField()
    flag_key = serializers.SerializerMethodField(
        help_text="names the row's flag; send it as seen_flag when the person ticks the row"
    )
    shop_text = serializers.SerializerMethodField(help_text="what Remember saves")
    shop_key = serializers.SerializerMethodField(
        help_text='what always-skip matches; "" = the row has no shop text'
    )
    saved_rule = serializers.SerializerMethodField()
    payment = serializers.SerializerMethodField()
    suggestion = serializers.SerializerMethodField()
    possibly_recorded = serializers.SerializerMethodField()
    possibly_reimported = serializers.SerializerMethodField()
    bulk_eligible = serializers.SerializerMethodField()
    result = serializers.SerializerMethodField()

    class Meta:
        model = PendingBankRow
        fields = [
            "id",
            "date",
            "amount_cents",
            "currency",
            "description",
            "merchant",
            "source",
            "direction",
            "hints",
            "status",
            "suggestion",
            "possibly_recorded",
            "possibly_reimported",
            "bulk_eligible",
            "result",
            "payment",
            "new_values",
            "skip_reason",
            "draft",
            "flag_key",
            "shop_text",
            "shop_key",
            "saved_rule",
        ]

    def _hint(self, row):
        return self.context["suggestions"].get(row.id)

    @extend_schema_field(RowDraftSerializer(allow_null=True))
    def get_draft(self, row):
        hint = self._hint(row)
        if hint is None:
            return None
        return drafts.shown(
            hint.draft, hint.flag_key, self.context["pickable"], self.context["solo"]
        )

    @extend_schema_field(serializers.CharField())
    def get_flag_key(self, row) -> str:
        hint = self._hint(row)
        return hint.flag_key if hint is not None else ""

    @extend_schema_field(serializers.CharField())
    def get_shop_text(self, row) -> str:
        return shop_rules.row_text(row)

    @extend_schema_field(serializers.CharField())
    def get_shop_key(self, row) -> str:
        return shop_rules.shop_key(row)

    @extend_schema_field(SavedRuleSerializer(allow_null=True))
    def get_saved_rule(self, row):
        hint = self._hint(row)
        rule = hint.saved_rule if hint is not None else None
        if rule is None:
            return None
        rule.exact = shop_rules.is_exact(rule, row)
        rule.outranks = shop_rules.outranks_remember(rule, row)
        rule.same_shop = shop_rules.merchant_key(rule.match_text) == shop_rules.shop_key(row)
        return SavedRuleSerializer(rule).data

    @extend_schema_field(SuggestionSerializer(allow_null=True))
    def get_suggestion(self, row):
        hint = self._hint(row)
        return SuggestionSerializer(hint).data if hint is not None else None

    @extend_schema_field(PossiblyRecordedSerializer(allow_null=True))
    def get_possibly_recorded(self, row):
        hint = self._hint(row)
        if hint is None or hint.possibly_recorded is None:
            return None
        return PossiblyRecordedSerializer(hint.possibly_recorded).data

    @extend_schema_field(PossiblyReimportedSerializer(allow_null=True))
    def get_possibly_reimported(self, row):
        hint = self._hint(row)
        if hint is None or hint.possibly_reimported is None:
            return None
        return PossiblyReimportedSerializer(hint.possibly_reimported).data

    @extend_schema_field(serializers.BooleanField())
    def get_bulk_eligible(self, row) -> bool:
        hint = self._hint(row)
        return hint is not None and hint.bulk_eligible

    @extend_schema_field(PaymentSerializer(allow_null=True))
    def get_payment(self, row):
        if row.payment_part is None:
            return None
        hint = self._hint(row)
        parts = hint.parts if hint is not None else []
        merged = hint.merged if hint is not None else None
        return PaymentSerializer(
            {
                "key": row.payment_key,
                "merged": bool(parts) or (row.merged and row.status != "pending"),
                "part": row.payment_part,
                "of": row.payment_parts,
                "parts": parts,
                "amount_cents": merged.amount_cents if merged else None,
                "original_amount_cents": merged.original_amount_cents if merged else None,
                "original_currency": merged.original_currency if merged else None,
            }
        ).data

    @extend_schema_field(RowResultSerializer(allow_null=True))
    def get_result(self, row):
        if row.status == "pending":
            return None
        expense = row.expense if row.status != "skipped" else None
        return RowResultSerializer(
            {
                "expense": expense.id if expense else None,
                "description": expense.description if expense else "",
                "category_name": expense.category.name if expense else "",
                "deleted": bool(expense and expense.deleted_at is not None),
            }
        ).data


class CategorySplitSerializer(serializers.Serializer):
    preset = serializers.CharField()
    params = serializers.DictField()


class ReviewCountsSerializer(serializers.Serializer):
    to_review = serializers.IntegerField()
    suggested = serializers.IntegerField()
    possibly_added = serializers.IntegerField()
    done = serializers.IntegerField()
    skipped = serializers.IntegerField()


class CurrencyTotalSerializer(serializers.Serializer):
    currency = serializers.CharField()
    cents = serializers.IntegerField()


class BulkSummarySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    totals = CurrencyTotalSerializer(many=True)


class ReviewListSerializer(serializers.Serializer):
    rows = ReviewRowSerializer(many=True)
    last_upload = LastUploadSerializer(
        allow_null=True, help_text="my newest upload into this group: what it skipped (061)"
    )
    counts = ReviewCountsSerializer()
    bulk = BulkSummarySerializer(help_text="the Suggested rows: what bulk accept would add")
    category_splits = serializers.DictField(
        child=CategorySplitSerializer(),
        help_text="the Shared split per leaf category id, used when a row's category changes",
    )


class ResolveSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["shared", "personal", "skip"])
    category = serializers.IntegerField(required=False, min_value=0, max_value=INT_MAX)
    preset = serializers.CharField(required=False)
    params = serializers.DictField(required=False)
    remember = serializers.BooleanField(required=False, default=False)
    description = serializers.CharField(required=False, max_length=300)


class DraftItemSerializer(serializers.Serializer):
    """Only the fields that changed; null = back to the suggestion."""

    row = StrictInt(min_value=0)
    include = serializers.BooleanField(required=False, allow_null=True)
    category = serializers.IntegerField(
        required=False, allow_null=True, min_value=0, max_value=INT_MAX
    )
    description = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=300
    )
    decision = serializers.ChoiceField(
        choices=["shared", "personal", "skip"], required=False, allow_null=True
    )
    remember = serializers.BooleanField(required=False, allow_null=True)
    seen_flag = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=30,
        help_text="with include: the row's flag_key as the person saw it",
    )


class DraftsSerializer(serializers.Serializer):
    items = DraftItemSerializer(many=True, min_length=1, max_length=500)

    def validate_items(self, items):
        rows = [i["row"] for i in items]
        if len(set(rows)) != len(rows):
            raise serializers.ValidationError("a row appears twice")
        return items


class DraftRefusedSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    code = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)


class DraftsResultSerializer(serializers.Serializer):
    saved = serializers.ListField(child=serializers.IntegerField())
    refused = DraftRefusedSerializer(many=True)


class OwnAccountNameSerializer(serializers.ModelSerializer):
    class Meta:
        model = OwnAccountName
        fields = ["id", "text"]


class OwnAccountNameWriteSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=300, allow_blank=True)


class ResolvedSerializer(serializers.Serializer):
    row = PendingBankRowSerializer()
    expense = serializers.IntegerField(allow_null=True)
    rule = serializers.IntegerField(allow_null=True)


class BankLinkSerializer(serializers.Serializer):
    expense = serializers.IntegerField(min_value=0, max_value=INT_MAX)


class BulkResolveSerializer(serializers.Serializer):
    row_ids = serializers.ListField(
        child=StrictInt(min_value=0),
        required=False,
        min_length=1,
        max_length=500,
    )
    all = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if ("row_ids" in attrs) == bool(attrs.get("all")):
            raise serializers.ValidationError("send either row_ids or all: true")
        return attrs


class BulkCreatedSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    expense = serializers.IntegerField()


class BulkRefusedSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    code = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)


class BulkResultSerializer(serializers.Serializer):
    created = BulkCreatedSerializer(many=True)
    refused = BulkRefusedSerializer(many=True)
    totals = CurrencyTotalSerializer(many=True, help_text="over the created rows only")


class ChosenItemSerializer(serializers.Serializer):
    row = StrictInt(min_value=0)
    decision = serializers.ChoiceField(choices=["shared", "personal", "skip"])
    category = serializers.IntegerField(required=False, min_value=0, max_value=INT_MAX)
    preset = serializers.CharField(required=False)
    params = serializers.DictField(required=False)
    description = serializers.CharField(required=False, max_length=300)
    remember = serializers.BooleanField(required=False, default=False)
    add_anyway = serializers.BooleanField(
        required=False,
        default=False,
        help_text="the person saw this row's possibly-added flag and adds it anyway",
    )


class ResolveChosenSerializer(serializers.Serializer):
    items = ChosenItemSerializer(many=True, min_length=1, max_length=500)

    def validate_items(self, items):
        rows = [i["row"] for i in items]
        if len(set(rows)) != len(rows):
            raise serializers.ValidationError("a row appears twice")
        return items


class ChosenResultSerializer(BulkResultSerializer):
    skipped = serializers.ListField(child=serializers.IntegerField(), help_text="row ids skipped")


class ShopRuleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True, allow_null=True)

    class Meta:
        model = ShopRule
        fields = [
            "id",
            "match_text",
            "action",
            "category",
            "category_name",
            "preset",
            "params",
            "created_by",
            "last_used_at",
        ]


class ShopRuleWriteSerializer(serializers.Serializer):
    match_text = serializers.CharField(max_length=200)
    category = serializers.IntegerField(min_value=0, max_value=INT_MAX)
    preset = serializers.CharField()
    params = serializers.DictField(required=False)


class MerchantMemorySerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = MerchantMemory
        fields = [
            "id",
            "merchant_key",
            "description",
            "category",
            "category_name",
            "preset",
            "params",
            "times_used",
            "last_used_at",
        ]


class MerchantQuerySerializer(serializers.Serializer):
    text = serializers.CharField(required=False, max_length=300)


# ---- Exchange rates an import needs (049) ----


class ManualRateSerializer(serializers.Serializer):
    currency = serializers.CharField(help_text="three-letter code, not EUR")
    # `from` is a Python keyword, so the field is declared under another name and renamed.
    from_ = serializers.DateField()
    to = serializers.DateField()
    rate = serializers.CharField(
        help_text="units of `currency` per 1 EUR as a decimal string, at most 8 decimals"
    )

    def get_fields(self):
        fields = super().get_fields()
        fields["from"] = fields.pop("from_")
        return fields


class MissingRatesSerializer(serializers.Serializer):
    currency = serializers.CharField()
    to = serializers.DateField(help_text="last day without a rate")
    days = serializers.IntegerField(help_text="days without a rate between from and to")

    def get_fields(self):
        fields = super().get_fields()
        fields["from"] = serializers.DateField(help_text="first day without a rate")
        return fields


MANUAL_RATES_HELP = (
    "049: one typed rate per currency and date range, used only for days no source has; "
    "send it after a `rates_missing` refusal"
)


# ---- Splitwise CSV import (035) ----


class SplitwiseCsvRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    people = serializers.CharField(
        required=False,
        help_text='JSON object {"<Splitwise name>": <member id> | {"profile": <profile id>} | '
        '"new" | "ignore"}; '
        "omit it to get the file summary and suggested matches only",
    )
    date_order = serializers.ChoiceField(choices=["dmy", "mdy"], required=False)
    accept_deleted = serializers.BooleanField(required=False, default=False)
    accept_other_route = serializers.BooleanField(
        required=False,
        default=False,
        help_text="import although the group already holds an API-key import of Splitwise (046)",
    )
    personal = serializers.CharField(
        required=False,
        help_text='JSON object {"<CSV line>": "<Splitwise name>" | "skip"}: who paid each row '
        "the export shows with every person at 0.00 (045); an explicit choice wins over markers",
    )
    markers = serializers.CharField(
        required=False,
        help_text='JSON object {"<Splitwise name>": {"text": "<marker>", "at": "start" | "end"}}; '
        "omit it to leave the marker rule off",
    )
    manual_rates = serializers.CharField(
        required=False,
        help_text='JSON list [{"currency", "from", "to", "rate"}]; ' + MANUAL_RATES_HELP,
    )


class SplitwiseCsvPersonSerializer(serializers.Serializer):
    name = serializers.CharField()
    has_amounts = serializers.BooleanField()
    suggested_member_id = serializers.IntegerField(allow_null=True)
    suggested_profile_id = serializers.IntegerField(
        allow_null=True, help_text="a remembered account not yet in this group (050)"
    )
    suggested_new = serializers.BooleanField(
        help_text="remembered as a person with no account and no member of that name here"
    )
    remembered = serializers.BooleanField(help_text="the suggestion comes from an earlier import")


class SplitwiseCsvFileSerializer(serializers.Serializer):
    rows = serializers.IntegerField()
    date_from = serializers.DateField(allow_null=True)
    date_to = serializers.DateField(allow_null=True)
    currencies = serializers.ListField(child=serializers.CharField())
    decimal = serializers.CharField()
    date_format = serializers.CharField()
    date_ambiguous = serializers.BooleanField()
    people = SplitwiseCsvPersonSerializer(many=True)


class SplitwiseCsvSkippedSerializer(serializers.Serializer):
    existing = serializers.IntegerField()
    zero_cost = serializers.IntegerField()
    no_effect = serializers.IntegerField()
    personal_skipped = serializers.IntegerField()


class SplitwiseCsvPersonalCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField(
        help_text="rows someone paid for themselves, not imported before"
    )
    by_marker = serializers.IntegerField()
    by_hand = serializers.IntegerField()
    skipped = serializers.IntegerField()
    unresolved = serializers.IntegerField()


class SplitwiseCsvCountsSerializer(serializers.Serializer):
    expenses = serializers.IntegerField(help_text="shared expenses to create (personal excluded)")
    payments = serializers.IntegerField(help_text="payments to create")
    skipped = SplitwiseCsvSkippedSerializer()
    personal = SplitwiseCsvPersonalCountsSerializer()
    adjusted = serializers.IntegerField()
    foreign = serializers.IntegerField()
    unknown_categories = serializers.IntegerField()


class SplitwiseCsvShareSerializer(serializers.Serializer):
    name = serializers.CharField()
    cents = serializers.IntegerField()


class SplitwiseCsvRowSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=["expense", "payment", "skipped"])
    status = serializers.CharField(
        help_text="new | existing | zero_cost | no_effect | personal_skipped | unassigned"
    )
    date = serializers.DateField()
    description = serializers.CharField(allow_blank=True)
    category = serializers.CharField(allow_blank=True)
    amount_cents = serializers.IntegerField()
    currency = serializers.CharField()
    original_amount_cents = serializers.IntegerField(allow_null=True)
    original_currency = serializers.CharField(allow_null=True)
    payers = SplitwiseCsvShareSerializer(many=True)
    splits = SplitwiseCsvShareSerializer(many=True)
    flags = serializers.ListField(child=serializers.CharField())


class SplitwiseCsvPersonalRowSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    date = serializers.DateField()
    description = serializers.CharField(allow_blank=True, help_text="as in the file")
    stored_description = serializers.CharField(
        allow_blank=True, help_text="what the import stores (a matched marker removed)"
    )
    amount_cents = serializers.IntegerField(help_text="in the row's currency")
    currency = serializers.CharField()
    category = serializers.CharField(allow_blank=True)
    assigned_to = serializers.CharField(allow_null=True, help_text="Splitwise name")
    how = serializers.ChoiceField(choices=["marker", "hand"], allow_null=True)
    skipped = serializers.BooleanField()
    ambiguous = serializers.ListField(
        child=serializers.CharField(), help_text="people whose markers all matched this row"
    )


class SplitwiseCsvBalanceSerializer(serializers.Serializer):
    name = serializers.CharField()
    member_id = serializers.IntegerField(allow_null=True, help_text="null for a new person")
    currency = serializers.CharField()
    file_cents = serializers.IntegerField()
    ours_cents = serializers.IntegerField()
    deleted_cents = serializers.IntegerField()
    whole_group_cents = serializers.IntegerField(allow_null=True)
    status = serializers.ChoiceField(
        choices=["ok", "ok_adjusted", "deleted_here", "diff", "not_compared"]
    )


class SplitwiseCsvHeldRowSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["expense", "payment"])
    date = serializers.DateField()
    description = serializers.CharField(allow_blank=True)
    amount_cents = serializers.IntegerField()
    members = serializers.ListField(child=serializers.CharField())


class SplitwiseCsvErrorSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    code = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)


class SplitwiseTableShareSerializer(serializers.Serializer):
    name = serializers.CharField()
    cents = serializers.IntegerField()


class SplitwiseTableRowSerializer(serializers.Serializer):
    """One row of the desktop preview table (053), the same shape for the CSV and API routes."""

    ref = serializers.CharField(help_text="the CSV line number or the Splitwise expense id")
    date = serializers.DateField(allow_null=True)
    description = serializers.CharField(allow_blank=True)
    category = serializers.CharField(allow_blank=True)
    amount_cents = serializers.IntegerField(
        help_text="group currency; a skipped row: its own cost in `currency`"
    )
    currency = serializers.CharField()
    original_amount_cents = serializers.IntegerField(allow_null=True)
    original_currency = serializers.CharField(allow_null=True)
    converted = serializers.BooleanField(help_text="converted from another currency")
    status = serializers.ChoiceField(choices=["shared", "personal", "payment", "skipped"])
    skip_reason = serializers.CharField(
        allow_null=True,
        help_text="existing | zero_cost | no_effect | personal_skipped | unassigned | deleted",
    )
    payers = SplitwiseTableShareSerializer(many=True, help_text="paid, group currency")
    shares = SplitwiseTableShareSerializer(
        many=True, help_text="owed, group currency; a payment: who received it"
    )


class SplitwiseCsvPreviewSerializer(serializers.Serializer):
    file = SplitwiseCsvFileSerializer()
    mapped = serializers.BooleanField()
    counts = SplitwiseCsvCountsSerializer()
    rows = SplitwiseCsvRowSerializer(many=True, help_text="the first 20 rows of the file")
    table = SplitwiseTableRowSerializer(many=True, help_text="every row of the file (053)")
    balances = SplitwiseCsvBalanceSerializer(many=True)
    personal_rows = SplitwiseCsvPersonalRowSerializer(
        many=True, help_text="every row someone paid for themselves, not imported before"
    )
    only_ours = SplitwiseCsvHeldRowSerializer(many=True)
    deleted_here = SplitwiseCsvHeldRowSerializer(many=True)
    errors = SplitwiseCsvErrorSerializer(many=True)
    can_import = serializers.BooleanField()
    refusal_code = serializers.CharField(allow_null=True)
    refusal = serializers.CharField(allow_null=True)
    other_route_present = serializers.BooleanField(
        help_text="the group holds a Splitwise import made with an API key (046)"
    )
    rates_missing = MissingRatesSerializer(
        many=True, help_text="with refusal rates_missing: the days to type a rate for"
    )
    home_rates_missing = MissingRatesSerializer(
        many=True, help_text="the group currency's days Home analytics will lack; not blocking"
    )


class SplitwiseCsvMemberSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()


class SplitwiseCsvImportResultSerializer(serializers.Serializer):
    batch_id = serializers.IntegerField()
    created_expenses = serializers.IntegerField()
    created_payments = serializers.IntegerField()
    skipped = serializers.IntegerField()
    adjusted = serializers.IntegerField()
    created_personal = serializers.IntegerField()
    members_created = SplitwiseCsvMemberSerializer(many=True)
    accounts_added = SplitwiseCsvMemberSerializer(
        many=True, help_text="members added for existing accounts (050)"
    )


# --- Bank formats (042; the person's own since 060) ---


class BankAmountSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["signed", "direction", "debit_credit"])
    column = serializers.CharField(required=False)
    money_out = serializers.ChoiceField(choices=["negative", "positive"], required=False)
    direction_column = serializers.CharField(required=False)
    out = serializers.ListField(child=serializers.CharField(), required=False)
    # `in` is a keyword: declared through the field name below.
    skip = serializers.ListField(child=serializers.CharField(), required=False)
    debit = serializers.CharField(required=False)
    credit = serializers.CharField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        fields["in"] = serializers.ListField(child=serializers.CharField(), required=False)
        return fields


class BankStatusFilterSerializer(serializers.Serializer):
    column = serializers.CharField()
    keep = serializers.ListField(child=serializers.CharField())


DATE_FORMAT_CHOICES = [
    "DD.MM.YYYY",
    "DD/MM/YYYY",
    "DD-MM-YYYY",
    "YYYY-MM-DD",
    "DD.MM.YY",
    "YYYY-MM-DD HH:MM:SS",
]


class BankSkipRuleSerializer(serializers.Serializer):
    column = serializers.CharField()
    values = serializers.ListField(child=serializers.CharField())
    known = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        help_text="set by the server from the sample; any other value is kept and marked new",
    )


class BankMappingSerializer(serializers.Serializer):
    """Shape only, for the schema: `formats.clean_mapping` is the one validator."""

    file_type = serializers.ChoiceField(choices=["csv", "xlsx"])
    sheet = serializers.CharField(allow_null=True)
    encoding = serializers.CharField(allow_null=True)
    delimiter = serializers.CharField(allow_null=True)
    date_column = serializers.CharField()
    date_format = serializers.ChoiceField(choices=DATE_FORMAT_CHOICES)
    amount = BankAmountSerializer()
    decimal = serializers.ChoiceField(choices=[".", ","])
    thousands = serializers.CharField(allow_null=True)
    description_columns = serializers.ListField(child=serializers.CharField())
    merchant_column = serializers.CharField(allow_null=True)
    reference_column = serializers.CharField(allow_null=True)
    currency_column = serializers.CharField(allow_null=True)
    fee_column = serializers.CharField(
        allow_null=True, help_text="a fee added to what left the account (Revolut `Fee`)"
    )
    hint_columns = serializers.ListField(child=serializers.CharField())
    status = BankStatusFilterSerializer(allow_null=True)
    money_in = serializers.BooleanField()
    shop_amount_column = serializers.CharField(
        required=False,
        help_text="what the shop got (Wise `Target amount`), to merge a payment paid from "
        "several balances (061); absent = not mapped",
    )
    shop_currency_column = serializers.CharField(required=False)
    merge_parts = serializers.BooleanField(
        required=False,
        help_text="lines sharing a Bank row id become one payment in review; absent = true",
    )
    skip_rules = BankSkipRuleSerializer(
        many=True, required=False, help_text="skip lines by a column's value (064); absent = none"
    )


class BankGuessesSerializer(serializers.Serializer):
    date_column = serializers.CharField(allow_null=True)
    date_format = serializers.CharField(allow_null=True)
    amount_mode = serializers.CharField(allow_null=True)
    amount_column = serializers.CharField(allow_null=True)
    debit_column = serializers.CharField(allow_null=True)
    credit_column = serializers.CharField(allow_null=True)
    money_out = serializers.CharField()
    decimal = serializers.CharField(allow_null=True)
    thousands = serializers.CharField(allow_null=True)
    description_columns = serializers.ListField(child=serializers.CharField())
    merchant_column = serializers.CharField(allow_null=True)
    reference_column = serializers.CharField(allow_null=True)
    currency_column = serializers.CharField(allow_null=True)
    direction_column = serializers.CharField(allow_null=True)
    direction_out = serializers.ListField(child=serializers.CharField())
    direction_in = serializers.ListField(child=serializers.CharField())
    status_column = serializers.CharField(allow_null=True)
    status_keep = serializers.ListField(child=serializers.CharField())
    hint_columns = serializers.ListField(child=serializers.CharField())
    fee_column = serializers.CharField(allow_null=True)
    shop_amount_column = serializers.CharField(allow_null=True)
    shop_currency_column = serializers.CharField(allow_null=True)


class BankRawLineSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    cells = serializers.ListField(child=serializers.CharField(allow_blank=True))


class BankColumnSerializer(serializers.Serializer):
    name = serializers.CharField(help_text="as written in the file")
    key = serializers.CharField(help_text="normalised: compare columns by this, never by name")
    values = serializers.ListField(
        child=serializers.CharField(), help_text="most frequent non-blank cells, at most 30"
    )
    distinct = serializers.IntegerField(
        help_text="how many different values; a skip rule needs at most 30 (064)"
    )


class BankColumnDiffSerializer(serializers.Serializer):
    missing = serializers.ListField(child=serializers.CharField())
    added = serializers.ListField(child=serializers.CharField())


class BankSniffRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    sheet = serializers.CharField(required=False, max_length=200)
    encoding = serializers.ChoiceField(choices=["utf-8", "cp1252", "latin-1"], required=False)
    delimiter = serializers.ChoiceField(choices=[",", ";", "\t", "|"], required=False)
    header_row = serializers.IntegerField(min_value=1, max_value=INT_MAX, required=False)
    format = serializers.IntegerField(
        min_value=1,
        max_value=INT_MAX,
        required=False,
        help_text="one of your formats: adds `diff` against it",
    )


class BankSniffSerializer(serializers.Serializer):
    file_type = serializers.ChoiceField(choices=["csv", "xlsx"])
    sheets = serializers.ListField(child=serializers.CharField())
    sheet = serializers.CharField(allow_null=True)
    encoding = serializers.CharField(allow_null=True)
    delimiter = serializers.CharField(allow_null=True)
    header_row = serializers.IntegerField(allow_null=True)
    columns = BankColumnSerializer(many=True)
    guesses = BankGuessesSerializer()
    lines = BankRawLineSerializer(many=True)
    diff = BankColumnDiffSerializer(allow_null=True)


class BankPreviewRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    mapping = serializers.CharField(help_text="the mapping as a JSON string")
    header_row = serializers.IntegerField(min_value=1, max_value=INT_MAX, required=False)


class FormatSaveRequestSerializer(BankPreviewRequestSerializer):
    name = serializers.CharField(allow_blank=True, trim_whitespace=False)


class FormatRemapRequestSerializer(BankPreviewRequestSerializer):
    name = serializers.CharField(allow_blank=True, trim_whitespace=False, required=False)


class BankCellErrorSerializer(serializers.Serializer):
    column = serializers.CharField()
    value = serializers.CharField(allow_blank=True)
    code = serializers.CharField()


class BankPreviewRowSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=["out", "in", "skipped", "identical", "error"])
    skip_reason = serializers.CharField(allow_blank=True)
    same_as = serializers.IntegerField(
        allow_null=True, help_text="an identical line (061): the earlier line it repeats"
    )
    payment_part = serializers.IntegerField(
        allow_null=True, help_text="part n of a payment paid from several balances (061)"
    )
    payment_parts = serializers.IntegerField(allow_null=True)
    date = serializers.DateField(allow_null=True)
    amount_cents = serializers.IntegerField(allow_null=True)
    currency = serializers.CharField(
        allow_null=True, help_text="null: no currency column, rows take the group's currency"
    )
    description = serializers.CharField(allow_null=True, allow_blank=True)
    merchant = serializers.CharField(allow_null=True, allow_blank=True)
    hints = BankHintSerializer(many=True)
    errors = BankCellErrorSerializer(many=True)


class BankFileErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class BankPreviewCountsSerializer(serializers.Serializer):
    out = serializers.IntegerField()
    # `in` is a keyword: declared in get_fields.
    skipped = serializers.IntegerField()
    ignored = serializers.IntegerField()
    errors = serializers.IntegerField()
    identical = serializers.IntegerField(help_text="lines repeating an earlier one (061)")
    payment_groups = serializers.IntegerField(help_text="payments paid from several balances (061)")

    def get_fields(self):
        fields = super().get_fields()
        fields["in"] = serializers.IntegerField()
        return fields


class BankPreviewSerializer(serializers.Serializer):
    header_row = serializers.IntegerField()
    columns = serializers.ListField(child=serializers.CharField())
    clean = serializers.BooleanField()
    counts = BankPreviewCountsSerializer()
    skipped = serializers.DictField(child=serializers.IntegerField())
    totals = CurrencyTotalSerializer(many=True, help_text="money out only")
    file_errors = BankFileErrorSerializer(many=True)
    rows = BankPreviewRowSerializer(many=True)


class BankFormatSerializer(serializers.ModelSerializer):
    columns = serializers.ListField(child=serializers.CharField(), read_only=True)
    column_keys = serializers.SerializerMethodField()
    column_count = serializers.SerializerMethodField()
    imports_count = serializers.IntegerField(read_only=True)
    mapping = serializers.SerializerMethodField()

    class Meta:
        model = BankFormat
        fields = [
            "id",
            "name",
            "file_type",
            "columns",
            "column_keys",
            "column_count",
            "mapping",
            "imports_count",
            "created_at",
            "updated_at",
            "last_used_at",
        ]
        read_only_fields = ["file_type"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_column_keys(self, fmt: BankFormat) -> list[str]:
        from importers.banks.common import normalise_header

        return [normalise_header(c) for c in fmt.columns]

    @extend_schema_field(serializers.IntegerField())
    def get_column_count(self, fmt: BankFormat) -> int:
        return len(fmt.columns)

    @extend_schema_field(BankMappingSerializer)
    def get_mapping(self, fmt: BankFormat) -> dict:
        from importers.banks.formats import display_mapping

        return display_mapping(fmt.mapping, fmt.columns)


class BankFormatPatchSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True, trim_whitespace=False, required=False)
    mapping = serializers.JSONField(
        required=False, help_text="new settings against the stored columns (no file)"
    )


class RefundTargetSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    description = serializers.CharField()
    date = serializers.DateField()
    amount_cents = serializers.IntegerField()
    currency = serializers.CharField()


# ---- Splitwise API import page (046) ----


class SplitwisePersonRefSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class SplitwiseImportedIntoSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    name = serializers.CharField()


class SplitwiseGroupRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField(allow_blank=True)
    members = SplitwisePersonRefSerializer(many=True)
    imported_into = SplitwiseImportedIntoSerializer(
        many=True, help_text="your Sharelo groups an earlier import of it went into"
    )
    imported_elsewhere = serializers.BooleanField(
        help_text="also imported into a group you are not in (never named)"
    )


class SplitwiseGroupListSerializer(serializers.Serializer):
    me = SplitwisePersonRefSerializer()
    groups = SplitwiseGroupRowSerializer(many=True)


class SplitwiseStatsRequestSerializer(serializers.Serializer):
    splitwise_group_id = serializers.IntegerField(min_value=1)


class SplitwisePersonSerializer(serializers.Serializer):
    sw_user_id = serializers.IntegerField()
    name = serializers.CharField()
    has_amounts = serializers.BooleanField()
    is_me = serializers.BooleanField()


class SplitwiseStatsSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    expenses = serializers.IntegerField()
    payments = serializers.IntegerField()
    deleted = serializers.IntegerField()
    first_date = serializers.DateField(allow_null=True)
    last_date = serializers.DateField(allow_null=True)
    currencies = serializers.DictField(child=serializers.IntegerField())
    suggested_currency = serializers.CharField()
    people = SplitwisePersonSerializer(many=True)


class SplitwiseNewTargetSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    currency = serializers.RegexField(r"^[A-Z]{3}$")


class SplitwiseTargetSerializer(serializers.Serializer):
    group_id = serializers.IntegerField(
        required=False, help_text="one of your groups; or send `new` instead"
    )
    new = SplitwiseNewTargetSerializer(required=False)


class SplitwiseImportRequestSerializer(serializers.Serializer):
    splitwise_group_id = serializers.IntegerField(min_value=1)
    target = SplitwiseTargetSerializer()
    people = serializers.DictField(
        child=serializers.JSONField(),
        help_text='{"<Splitwise user id>": <member id> | {"profile": <profile id>} | "me" | '
        '"new" | "ignore"}',
    )
    accept_other_route = serializers.BooleanField(
        required=False,
        default=False,
        help_text="import although the group already holds a CSV import of Splitwise",
    )
    manual_rates = ManualRateSerializer(many=True, required=False, help_text=MANUAL_RATES_HELP)


class SplitwiseApiCountsSerializer(serializers.Serializer):
    expenses = serializers.IntegerField(help_text="shared expenses to create")
    personal = serializers.IntegerField(help_text="expenses someone paid for themselves")
    payments = serializers.IntegerField()
    foreign = serializers.IntegerField(help_text="rows converted at ECB rates")
    deleted_skipped = serializers.IntegerField()
    zero_cost_skipped = serializers.IntegerField()
    existing = serializers.IntegerField(help_text="already imported, skipped")
    unknown_categories = serializers.IntegerField()
    adjusted = serializers.IntegerField()


class SplitwiseApiRowSerializer(serializers.Serializer):
    sw_id = serializers.IntegerField()
    kind = serializers.CharField(help_text="expense | payment")
    date = serializers.DateField()
    description = serializers.CharField(allow_blank=True)
    category = serializers.CharField(allow_blank=True)
    unknown_category = serializers.CharField(allow_null=True)
    amount_cents = serializers.IntegerField()
    currency = serializers.CharField()
    original_amount_cents = serializers.IntegerField(allow_null=True)
    original_currency = serializers.CharField(allow_null=True)
    paid_by = serializers.ListField(child=serializers.CharField())
    paid_to = serializers.CharField(allow_null=True)


class SplitwiseHeldBySerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    name = serializers.CharField()


class SplitwiseExplainRowSerializer(serializers.Serializer):
    sw_id = serializers.IntegerField()
    date = serializers.DateField()
    description = serializers.CharField(allow_blank=True)
    currency_code = serializers.CharField(help_text="the row's own currency")
    cost_cents = serializers.IntegerField(help_text="in currency_code")
    own_cents = serializers.IntegerField(help_text="this person's paid − owed, in currency_code")
    x_cents = serializers.IntegerField(
        allow_null=True,
        help_text="the part in the line's currency; null for a row in another currency",
    )
    why = serializers.ChoiceField(choices=["held_elsewhere", "deleted_here", "conversion"])
    held_by = SplitwiseHeldBySerializer(
        allow_null=True, help_text="with held_elsewhere: your group that holds the row"
    )


class SplitwiseExplainSerializer(serializers.Serializer):
    shown_diff_cents = serializers.IntegerField(
        help_text="ours − splitwise at the latest rate, in the group currency"
    )
    in_currency_cents = serializers.IntegerField(
        help_text="Splitwise − the rows the group will hold, in the line's currency"
    )
    rates_cents = serializers.IntegerField(help_text="rates and rounding, in the group currency")
    unexplained_cents = serializers.IntegerField(
        help_text="in_currency − the listed rows' x_cents, in the line's currency"
    )
    rows = SplitwiseExplainRowSerializer(many=True)


class SplitwiseApiBalanceSerializer(serializers.Serializer):
    name = serializers.CharField()
    currency = serializers.CharField(help_text="the currency of splitwise_cents")
    splitwise_cents = serializers.IntegerField()
    ours_cents = serializers.IntegerField(help_text="what the group holds after the import")
    ours_currency = serializers.CharField(help_text="the currency of ours_cents: the group's")
    status = serializers.ChoiceField(choices=["ok", "ok_adjusted", "diff", "not_compared"])
    explain = SplitwiseExplainSerializer(
        allow_null=True, help_text="not_compared lines that differ only (051)"
    )


class SplitwiseApiErrorSerializer(serializers.Serializer):
    sw_id = serializers.IntegerField()
    code = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)


class SplitwiseApiTargetBodySerializer(serializers.Serializer):
    group_id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    currency = serializers.CharField()


class SplitwiseApiPreviewSerializer(serializers.Serializer):
    splitwise_group_name = serializers.CharField(allow_blank=True)
    target = SplitwiseApiTargetBodySerializer()
    counts = SplitwiseApiCountsSerializer()
    unknown_category_names = serializers.ListField(child=serializers.CharField())
    rows = SplitwiseApiRowSerializer(many=True)
    table = SplitwiseTableRowSerializer(many=True, help_text="every Splitwise row (053)")
    balances = SplitwiseApiBalanceSerializer(many=True)
    errors = SplitwiseApiErrorSerializer(many=True)
    other_route_present = serializers.BooleanField()
    can_import = serializers.BooleanField()
    nothing_new = serializers.BooleanField()
    refusal_code = serializers.CharField(allow_null=True)
    refusal = serializers.CharField(allow_null=True)
    imported_into = SplitwiseImportedIntoSerializer(
        allow_null=True, help_text="with rows_in_other_group: your group that holds the rows"
    )
    rates_missing = MissingRatesSerializer(
        many=True, help_text="with refusal rates_missing: the days to type a rate for"
    )
    home_rates_missing = MissingRatesSerializer(
        many=True, help_text="the group currency's days Home analytics will lack; not blocking"
    )


class SplitwiseMemberCreatedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()


class SplitwiseApiImportResultSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    group_name = serializers.CharField()
    batch_id = serializers.IntegerField()
    created_expenses = serializers.IntegerField()
    created_payments = serializers.IntegerField()
    skipped = serializers.IntegerField()
    adjusted = serializers.IntegerField()
    members_created = SplitwiseMemberCreatedSerializer(many=True)
    accounts_added = SplitwiseMemberCreatedSerializer(
        many=True, help_text="members added for existing accounts (050)"
    )


# ---- Splitwise people (050) ----


class SplitwiseAccountSerializer(serializers.Serializer):
    profile_id = serializers.IntegerField()
    display_name = serializers.CharField()
    via_group = serializers.CharField(help_text="one group you share with this person")


class SplitwiseRememberedSerializer(serializers.Serializer):
    splitwise_user_id = serializers.IntegerField()
    member_id = serializers.IntegerField(allow_null=True, help_text="a member of `group`")
    profile_id = serializers.IntegerField(allow_null=True, help_text="an account to add")
    new = serializers.BooleanField(help_text="a new person")


class SplitwisePeopleSerializer(serializers.Serializer):
    accounts = SplitwiseAccountSerializer(many=True)
    remembered = SplitwiseRememberedSerializer(many=True)
