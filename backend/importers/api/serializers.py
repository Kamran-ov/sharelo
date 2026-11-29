from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from importers.models import PendingBankRow, ShopRule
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
            "status",
        ]


class BankImportSerializer(serializers.Serializer):
    batch = BankBatchSerializer()
    rows = PendingBankRowSerializer(many=True)


class BankUploadResultSerializer(BankImportSerializer):
    ignored = serializers.IntegerField(help_text="rows that are not money out (top-ups, declined)")


class BankUploadSerializer(serializers.Serializer):
    file = serializers.FileField()


class SuggestionSerializer(serializers.Serializer):
    category = serializers.IntegerField(source="category.id")
    category_name = serializers.CharField(source="category.name")
    decision = serializers.ChoiceField(choices=["shared", "personal"])
    preset = serializers.CharField(help_text="the split the Shared button uses; never personal")
    params = serializers.DictField()
    basis = serializers.ChoiceField(choices=["rule", "history", "none"])
    rule = serializers.IntegerField(source="rule.id", allow_null=True, default=None)
    description = serializers.CharField(help_text="the remembered description, else the bank text")
    times_used = serializers.IntegerField(help_text="the shop's memory count; 0 when none")


class ReviewRowSerializer(serializers.ModelSerializer):
    suggestion = serializers.SerializerMethodField()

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
            "status",
            "suggestion",
        ]

    @extend_schema_field(SuggestionSerializer)
    def get_suggestion(self, row):
        return SuggestionSerializer(self.context["suggestions"][row.id]).data


class CategorySplitSerializer(serializers.Serializer):
    preset = serializers.CharField()
    params = serializers.DictField()


class ReviewListSerializer(serializers.Serializer):
    rows = ReviewRowSerializer(many=True)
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


class ResolvedSerializer(serializers.Serializer):
    row = PendingBankRowSerializer()
    expense = serializers.IntegerField(allow_null=True)
    rule = serializers.IntegerField(allow_null=True)


class ShopRuleSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = ShopRule
        fields = [
            "id",
            "match_text",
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


# ---- Splitwise CSV import (035) ----


class SplitwiseCsvRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    people = serializers.CharField(
        required=False,
        help_text='JSON object {"<Splitwise name>": <member id> | "new" | "ignore"}; '
        "omit it to get the file summary and suggested matches only",
    )
    date_order = serializers.ChoiceField(choices=["dmy", "mdy"], required=False)
    accept_deleted = serializers.BooleanField(required=False, default=False)


class SplitwiseCsvPersonSerializer(serializers.Serializer):
    name = serializers.CharField()
    has_amounts = serializers.BooleanField()
    suggested_member_id = serializers.IntegerField(allow_null=True)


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


class SplitwiseCsvCountsSerializer(serializers.Serializer):
    expenses = serializers.IntegerField(help_text="expenses to create")
    payments = serializers.IntegerField(help_text="payments to create")
    skipped = SplitwiseCsvSkippedSerializer()
    adjusted = serializers.IntegerField()
    foreign = serializers.IntegerField()
    unknown_categories = serializers.IntegerField()


class SplitwiseCsvShareSerializer(serializers.Serializer):
    name = serializers.CharField()
    cents = serializers.IntegerField()


class SplitwiseCsvRowSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=["expense", "payment", "skipped"])
    status = serializers.CharField(help_text="new | existing | zero_cost | no_effect")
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


class SplitwiseCsvPreviewSerializer(serializers.Serializer):
    file = SplitwiseCsvFileSerializer()
    mapped = serializers.BooleanField()
    counts = SplitwiseCsvCountsSerializer()
    rows = SplitwiseCsvRowSerializer(many=True, help_text="the first 20 rows of the file")
    balances = SplitwiseCsvBalanceSerializer(many=True)
    only_ours = SplitwiseCsvHeldRowSerializer(many=True)
    deleted_here = SplitwiseCsvHeldRowSerializer(many=True)
    errors = SplitwiseCsvErrorSerializer(many=True)
    can_import = serializers.BooleanField()
    refusal_code = serializers.CharField(allow_null=True)
    refusal = serializers.CharField(allow_null=True)


class SplitwiseCsvMemberSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()


class SplitwiseCsvImportResultSerializer(serializers.Serializer):
    batch_id = serializers.IntegerField()
    created_expenses = serializers.IntegerField()
    created_payments = serializers.IntegerField()
    skipped = serializers.IntegerField()
    adjusted = serializers.IntegerField()
    members_created = SplitwiseCsvMemberSerializer(many=True)
