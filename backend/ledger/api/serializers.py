from rest_framework import serializers

from accounts.api.serializers import StrictBooleanField
from ledger.models import (
    BudgetPeriod,
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Frequency,
    GroupKind,
    PaymentCadence,
    Receipt,
    RecurringRule,
    Settlement,
    SplitType,
)
from ledger.services import categories
from sharelo.params import DATE_MAX, DATE_MIN, INT_MAX, INT_MIN


class StrictInt(serializers.IntegerField):
    """JSON integers only: DRF's IntegerField would accept 50.0 and "50" for money.

    Bounded to Postgres `integer` by default (038): every id and `*_cents` column is one, and
    10**20 would otherwise reach the database and come back as a 500.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("max_value", INT_MAX)
        kwargs.setdefault("min_value", INT_MIN)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or not isinstance(data, int):
            self.fail("invalid")
        return super().to_internal_value(data)


class BoundedDate(serializers.DateField):
    """A date in years 1900–2999 (038): rate look-ups step back a week and analytics a year, so
    0001-01-01 or 9999-12-31 would leave Python's calendar and answer 500."""

    def to_internal_value(self, value):
        day = super().to_internal_value(value)
        if not DATE_MIN <= day <= DATE_MAX:
            raise serializers.ValidationError(
                f"expected a date in {DATE_MIN.year}..{DATE_MAX.year}"
            )
        return day


class IdMapField(serializers.DictField):
    """{"<member id>": int} → {member_id: int}."""

    child = StrictInt()

    def to_internal_value(self, data):
        out = super().to_internal_value(data)
        try:
            return {int(k): v for k, v in out.items()}
        except ValueError as exc:
            raise serializers.ValidationError("keys must be member ids") from exc


# ---- input ----


class TripDatesSerializer(serializers.Serializer):
    start_date = BoundedDate(required=False, allow_null=True)
    end_date = BoundedDate(required=False, allow_null=True)


class TripBudgetWriteSerializer(serializers.Serializer):
    amount_cents = StrictInt()
    person = serializers.ChoiceField(choices=["group", "me"], default="group")
    visible_to_others = StrictBooleanField(required=False)


class TripCreateSerializer(TripDatesSerializer):
    """A trip's details in the request that creates the group (091)."""

    budgets = TripBudgetWriteSerializer(many=True, required=False)


class GroupCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    currency = serializers.RegexField(r"^[A-Z]{3}$")
    as_main = serializers.BooleanField(required=False)
    # Absent: Home for the main group, else Other. An unknown one is `invalid_kind`, as in PATCH.
    kind = serializers.CharField(max_length=20, required=False)
    trip = TripCreateSerializer(required=False)
    pantry_on = StrictBooleanField(required=False)


class LinkSerializer(serializers.Serializer):
    active = serializers.BooleanField()


class GroupPatchSerializer(serializers.Serializer):
    # A plain CharField: an unknown kind is `invalid_kind` from the service, one refusal.
    kind = serializers.CharField(max_length=20, required=False)
    pantry_on = StrictBooleanField(required=False)


class HideSerializer(serializers.Serializer):
    hidden = serializers.BooleanField()


class JoinSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=100)


class ClaimSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()


class CategoryDefaultSerializer(serializers.Serializer):
    preset = serializers.CharField()
    params = serializers.DictField(required=False)


class ExpenseQuerySerializer(serializers.Serializer):
    date_from = BoundedDate(required=False)
    date_to = BoundedDate(required=False)
    category = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)
    member = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)
    # a `merchant_key` (031); blank is refused by CharField's default allow_blank=False
    merchant = serializers.CharField(required=False, max_length=300)
    page = serializers.IntegerField(required=False, min_value=1, max_value=INT_MAX)
    # 032: CharField trims, so a q of only spaces is blank and refused
    q = serializers.CharField(required=False, max_length=100)
    payer = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)
    min_amount = serializers.IntegerField(
        required=False, min_value=0, max_value=INT_MAX
    )  # integer cents
    max_amount = serializers.IntegerField(
        required=False, min_value=0, max_value=INT_MAX
    )  # integer cents
    source = serializers.CharField(required=False)
    # 063: the person filters of an Insights number
    share_of = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)
    group = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)


class RateQuerySerializer(serializers.Serializer):
    currency = serializers.RegexField(r"^[A-Z]{3}$")
    date = BoundedDate()


class ExpenseWriteSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=300)
    amount_cents = StrictInt(required=False)
    date = BoundedDate()
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all())
    payer_member = StrictInt(required=False)
    preset = serializers.CharField(required=False)
    params = serializers.DictField(required=False)
    original_currency = serializers.RegexField(r"^[A-Z]{3}$", required=False)
    original_amount_cents = StrictInt(required=False)
    rate_used = serializers.DecimalField(max_digits=18, decimal_places=8, required=False)
    payers = IdMapField(required=False)
    splits = IdMapField(required=False)
    split_type = serializers.ChoiceField(choices=SplitType.choices, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    per_day = StrictBooleanField(
        required=False,
        allow_null=True,
        help_text="whether a trip counts it per day (081); null = by date and category",
    )

    def validate(self, attrs):
        advanced = [k for k in ("payers", "splits", "split_type") if k in attrs]
        if advanced and len(advanced) != 3:
            raise serializers.ValidationError("payers, splits and split_type go together")
        if advanced and ("preset" in attrs or "params" in attrs or "payer_member" in attrs):
            raise serializers.ValidationError("use either preset or payers+splits")
        if "params" in attrs and "preset" not in attrs:
            # An expense stores no params: alone they would be dropped and the save look done.
            raise serializers.ValidationError("params go with preset")
        if self.partial:
            return attrs
        if "description" not in attrs:
            raise serializers.ValidationError("description is required")
        if advanced and "amount_cents" not in attrs:
            raise serializers.ValidationError("amount_cents is required with payers+splits")
        if not advanced and "payer_member" not in attrs and not self.context.get("solo"):
            raise serializers.ValidationError("payer_member is required")
        return attrs


class ExpenseCreateSerializer(ExpenseWriteSerializer):
    client_id = serializers.UUIDField(
        required=False,
        help_text="made on the device; the same id again answers 200 with the first expense",
    )


class ClientIdSerializer(serializers.Serializer):
    """Read on its own, before the rest of the body: a repeat is answered even when its category
    or its people have changed since."""

    client_id = serializers.UUIDField(required=False)


class ExpenseBulkSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=StrictInt(min_value=0), min_length=1, max_length=500, help_text="expense ids"
    )
    action = serializers.ChoiceField(choices=["set_category", "delete"])
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all(), required=False)

    def validate(self, attrs):
        if attrs["action"] == "set_category" and "category" not in attrs:
            raise serializers.ValidationError("set_category needs a category")
        return attrs


class ExpenseBulkResultSerializer(serializers.Serializer):
    updated = serializers.IntegerField(required=False, help_text="with set_category")
    deleted = serializers.IntegerField(required=False, help_text="with delete")


class SettlementWriteSerializer(serializers.Serializer):
    from_member = StrictInt()
    to_member = StrictInt()
    amount_cents = StrictInt()
    date = BoundedDate()
    notes = serializers.CharField(required=False, allow_blank=True)


class PaidSerializer(serializers.Serializer):
    amount_cents = StrictInt()
    after = StrictInt(help_text="`after` of GET groups/{id}/pay/{member}/")
    date = BoundedDate()


class PayServiceSerializer(serializers.Serializer):
    service = serializers.ChoiceField(choices=("revolut", "wise", "paypal"))
    name = serializers.CharField()
    url = serializers.CharField(
        allow_null=True, help_text="Null: the service documents no address, copy the name"
    )
    amount_in_link = serializers.BooleanField()


class PayBankSerializer(serializers.Serializer):
    iban = serializers.CharField()
    holder = serializers.CharField()
    reference = serializers.CharField()
    qr = serializers.ListField(
        child=serializers.CharField(),
        allow_null=True,
        help_text="European payment code, one string of 0 and 1 per row, without a margin",
    )


class PayOutSerializer(serializers.Serializer):
    to_member = serializers.IntegerField()
    name = serializers.CharField()
    amount_cents = serializers.IntegerField()
    currency = serializers.CharField()
    after = serializers.IntegerField(
        help_text="Newest payment from me to this person, 0 = none; send it back with paid"
    )
    services = PayServiceSerializer(many=True)
    bank = PayBankSerializer(allow_null=True)


class RemindedSerializer(serializers.Serializer):
    sent = serializers.BooleanField(
        help_text="False: no notification reached the person, and none was counted"
    )


class MoveToHomeSerializer(serializers.Serializer):
    to_profile = StrictInt()
    amount_cents = StrictInt()
    date = BoundedDate()


class RuleWriteSerializer(serializers.ModelSerializer):
    # Not required here because a solo group (036) fixes both; `validate` requires them otherwise.
    payer = serializers.IntegerField(required=False, min_value=INT_MIN, max_value=INT_MAX)
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all())
    amount_cents = StrictInt()
    frequency = serializers.ChoiceField(choices=Frequency.choices)
    # 038: next_occurrence/generate_due step through dates; year 9999 would leave the calendar
    start_date = BoundedDate()
    end_date = BoundedDate(required=False, allow_null=True)
    split_type = serializers.ChoiceField(choices=SplitType.choices, required=False)
    split_params = serializers.DictField(required=False)

    def validate(self, attrs):
        if not self.partial and not self.context.get("solo"):
            missing = {
                k: ["This field is required."] for k in ("payer", "split_type") if k not in attrs
            }
            if missing:
                raise serializers.ValidationError(missing)
        return attrs

    class Meta:
        model = RecurringRule
        fields = [
            "description",
            "amount_cents",
            "payer",
            "split_type",
            "split_params",
            "category",
            "frequency",
            "day_of_month",
            "month",
            "start_date",
            "end_date",
        ]
        extra_kwargs = {"month": {"required": False}, "end_date": {"required": False}}


# ---- output ----


class MemberSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()
    profile_id = serializers.IntegerField(allow_null=True)
    is_guest = serializers.BooleanField()
    status = serializers.ChoiceField(choices=["joined", "guest", "unclaimed", "ended"])


class ShareLinkSerializer(serializers.Serializer):
    share_token = serializers.CharField()


class GroupMemberSerializer(MemberSerializer):
    can_end_access = serializers.BooleanField(
        help_text="you joined earlier and this person still sees the group (067)"
    )
    can_restore_access = serializers.BooleanField(
        help_text="this person's access ended and you may give the name back (076)"
    )
    color_slot = serializers.IntegerField(
        help_text="1-8: the person's chart colour for this viewer (063); computed, never stored"
    )


class GroupSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    currency = serializers.CharField()
    is_main = serializers.BooleanField()
    link_active = serializers.BooleanField(allow_null=True)
    is_solo = serializers.BooleanField(help_text="exactly one member: a personal tracker (036)")
    kind = serializers.ChoiceField(
        choices=GroupKind.values, help_text="what the group is for (056); editable"
    )
    pantry_on = serializers.BooleanField(help_text="Pantry & meals is switched on (093)")


class GroupListRowSerializer(GroupSummarySerializer):
    """A `GET groups/` row (055 adds the overview columns; computed per request, never stored)."""

    member_count = serializers.IntegerField()
    my_net_cents = serializers.IntegerField(
        help_text="the session's member's net in the group currency: + is owed, - owes"
    )
    last_activity = serializers.DateField(
        allow_null=True, help_text="latest date of a live expense or live settlement"
    )
    first_date = serializers.DateField(allow_null=True, help_text="first live expense date")
    last_date = serializers.DateField(allow_null=True, help_text="last live expense date")
    years = serializers.ListField(
        child=serializers.IntegerField(), help_text="years with a live expense, ascending"
    )
    settled = serializers.BooleanField(help_text="every member's net in the group is 0")
    has_my_personal = serializers.BooleanField(
        help_text="a live personal expense of the session's member"
    )
    hidden_for_me = serializers.BooleanField(
        help_text="hidden by this person and nothing happened since (056)"
    )
    section = serializers.ChoiceField(
        choices=["main", "active", "settled", "hidden"],
        help_text="where the list shows the row; computed on the server only",
    )


class ReceiptStorageSerializer(serializers.Serializer):
    files = serializers.IntegerField()
    bytes = serializers.IntegerField()
    deleted_bytes = serializers.IntegerField(help_text="deleted, erased within 30 days")


class PausedRuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    description = serializers.CharField()
    member = serializers.IntegerField(help_text="whose access ended")
    needs_change = serializers.BooleanField(
        help_text="Resume is refused until another payer or split is chosen"
    )


class LeaveSerializer(serializers.Serializer):
    accept_open_balance = StrictBooleanField(required=False, default=False)


class LeaveResultSerializer(serializers.Serializer):
    left = serializers.BooleanField()


class GroupDetailSerializer(GroupSummarySerializer):
    share_token = serializers.CharField(allow_null=True)
    can_invite = serializers.BooleanField()
    members = GroupMemberSerializer(many=True)
    my_member_id = serializers.IntegerField()
    receipt_storage = ReceiptStorageSerializer()
    paused_rules = PausedRuleSerializer(
        many=True, help_text="rules the app paused because they need somebody without access (076)"
    )
    trip_start = serializers.DateField(
        allow_null=True, help_text="set: expenses can be counted per day or in advance (081)"
    )


class UnclaimedMemberSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    display_name = serializers.CharField()


class JoinPreviewSerializer(serializers.Serializer):
    group_name = serializers.CharField()
    currency = serializers.CharField()
    member_names = serializers.ListField(child=serializers.CharField())
    unclaimed_members = UnclaimedMemberSerializer(many=True)


class JoinResultSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    member_id = serializers.IntegerField()


class LinkResultSerializer(serializers.Serializer):
    link_active = serializers.BooleanField()


class HideResultSerializer(serializers.Serializer):
    hidden = serializers.BooleanField()


class MakeMainResultSerializer(serializers.Serializer):
    main_group_id = serializers.IntegerField()


class SubCategorySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    # 058: flags for pickers (archived/hidden/foreign are labels only) and the own style.
    own = serializers.BooleanField()
    archived = serializers.BooleanField()
    hidden = serializers.BooleanField()
    foreign = serializers.BooleanField()
    icon = serializers.ChoiceField(choices=[("", "")] + [(i, i) for i in categories.ICONS])
    color = serializers.ChoiceField(choices=[("", "")] + [(c, c) for c in categories.COLORS])


class CategoryTreeSerializer(SubCategorySerializer):
    children = SubCategorySerializer(many=True)


class CategoryNodeSerializer(SubCategorySerializer):
    """One saved node (058): a level-1 node carries its children, a level-2 node does not."""

    children = SubCategorySerializer(many=True, required=False)


class CategoryCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, allow_blank=True, trim_whitespace=False)
    parent = StrictInt(required=False, allow_null=True)
    icon = serializers.ChoiceField(
        choices=[("", "")] + [(i, i) for i in categories.ICONS], required=False
    )
    color = serializers.ChoiceField(
        choices=[("", "")] + [(c, c) for c in categories.COLORS], required=False
    )


class CategoryPatchSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=200, required=False, allow_blank=True, trim_whitespace=False
    )
    icon = serializers.ChoiceField(
        choices=[("", "")] + [(i, i) for i in categories.ICONS], required=False
    )
    color = serializers.ChoiceField(
        choices=[("", "")] + [(c, c) for c in categories.COLORS], required=False
    )
    archived = serializers.BooleanField(required=False)
    hidden = serializers.BooleanField(required=False)


class MergeLeftOutSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    name = serializers.CharField()
    expenses = serializers.IntegerField()
    shared_with = serializers.ListField(child=serializers.CharField())


class MergePreviewSerializer(serializers.Serializer):
    expenses = serializers.IntegerField()
    rules = serializers.IntegerField()
    shop_rules = serializers.IntegerField()
    memories = serializers.IntegerField()
    defaults = serializers.IntegerField()
    budget = serializers.ChoiceField(
        choices=["move", "drop", "mixed"],
        allow_null=True,
        help_text="only budgets the caller can see (071)",
    )
    left_out = MergeLeftOutSerializer(many=True)
    source_after = serializers.ChoiceField(choices=["archived", "hidden"])


class MergeRequestSerializer(serializers.Serializer):
    into = StrictInt()
    expected_expenses = StrictInt(min_value=0)


class MergeResultSerializer(serializers.Serializer):
    moved_expenses = serializers.IntegerField()
    rules = serializers.IntegerField()
    shop_rules = serializers.IntegerField()
    memories = serializers.IntegerField()
    defaults = serializers.IntegerField()
    budget = serializers.ChoiceField(
        choices=["move", "drop", "mixed"],
        allow_null=True,
        help_text="only budgets the caller can see (071)",
    )


# `{"<category id>": {preset, params}}`, as a raw OpenAPI schema: drf-spectacular cannot
# resolve a DictField of serializers.
CATEGORY_DEFAULTS_MAP = {
    "type": "object",
    "additionalProperties": {
        "type": "object",
        "properties": {
            "preset": {"type": "string"},
            "params": {"type": "object", "additionalProperties": {}},
        },
        "required": ["preset", "params"],
    },
}


class PayerOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpensePayer
        fields = ["member", "paid_cents"]


class SplitOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseSplit
        fields = ["member", "owed_cents"]


class ReceiptUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    upload_id = serializers.UUIDField(help_text="made on the device, one for each chosen file")


class ReceiptOutSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id")

    class Meta:
        model = Receipt
        fields = ["id", "kind", "bytes", "width", "height"]


class ExpenseOutSerializer(serializers.ModelSerializer):
    payers = PayerOutSerializer(many=True)
    splits = SplitOutSerializer(many=True)
    receipts = ReceiptOutSerializer(many=True)

    class Meta:
        model = Expense
        fields = [
            "id",
            "description",
            "amount_cents",
            "currency",
            "original_amount_cents",
            "original_currency",
            "rate_used",
            "date",
            "category",
            "split_type",
            "source",
            "recurring_rule",
            "notes",
            "per_day",
            "payers",
            "splits",
            "receipts",
            "created_at",
        ]


class SearchSummarySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    total_cents = serializers.IntegerField()
    our_share_cents = serializers.IntegerField()
    # 057: bounds of the amount range over every filter except min/max; null = no row
    amount_min_cents = serializers.IntegerField(allow_null=True)
    amount_max_cents = serializers.IntegerField(allow_null=True)
    # 063: set only with `share_of` / `payer` / `our_paid=1`
    share_of_cents = serializers.IntegerField(allow_null=True)
    payer_cents = serializers.IntegerField(allow_null=True)
    our_paid_cents = serializers.IntegerField(allow_null=True)


class ExpensePageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    month_totals = serializers.DictField(child=serializers.IntegerField())
    summary = SearchSummarySerializer()
    results = ExpenseOutSerializer(many=True)


class HomeExpenseOutSerializer(ExpenseOutSerializer):
    group_id = serializers.IntegerField()
    group_name = serializers.SerializerMethodField()
    home_amount_cents = serializers.SerializerMethodField()

    class Meta(ExpenseOutSerializer.Meta):
        fields = [*ExpenseOutSerializer.Meta.fields, "group_id", "group_name", "home_amount_cents"]

    def get_group_name(self, obj) -> str:
        return self.context["group_names"][obj.group_id]

    def get_home_amount_cents(self, obj) -> int:
        return self.context["home_cents"][obj.id]


class HomeExpensePageSerializer(serializers.Serializer):
    currency = serializers.CharField()
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    month_totals = serializers.DictField(child=serializers.IntegerField())
    summary = SearchSummarySerializer()
    results = HomeExpenseOutSerializer(many=True)


class DescribedSplitSerializer(serializers.Serializer):
    preset = serializers.ChoiceField(choices=SplitType.choices)
    params = serializers.DictField()


class DescribedSerializer(serializers.Serializer):
    description = serializers.CharField()
    category = serializers.IntegerField(allow_null=True, help_text="null: not offered to you")
    split = DescribedSplitSerializer(allow_null=True, help_text="null: only exact cents repeat it")
    payer = serializers.IntegerField(allow_null=True)
    last_date = serializers.DateField(allow_null=True)


class RateOutSerializer(serializers.Serializer):
    currency = serializers.CharField()
    date = serializers.DateField()
    rate = serializers.CharField()
    # 049: where the expense currency's rate came from (the group currency's is not reported).
    source = serializers.ChoiceField(choices=["ecb", "secondary", "manual", "fixed"])


class TransferSerializer(serializers.Serializer):
    from_member = serializers.IntegerField()
    to_member = serializers.IntegerField()
    amount_cents = serializers.IntegerField()
    can_move_to_home = serializers.BooleanField()
    to_profile = serializers.IntegerField(allow_null=True)


class MemberBalanceSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()
    paid = serializers.IntegerField()
    owed_share = serializers.IntegerField()
    net = serializers.IntegerField()


class BalancesSerializer(serializers.Serializer):
    currency = serializers.CharField()
    nets = serializers.DictField(child=serializers.IntegerField())
    transfers = TransferSerializer(many=True)
    members = MemberBalanceSerializer(many=True)


class SummaryGroupSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class SummaryMemberSerializer(MemberBalanceSerializer):
    display_name = serializers.CharField()


class SummaryTransferSerializer(serializers.Serializer):
    from_member = serializers.IntegerField()
    to_member = serializers.IntegerField()
    amount_cents = serializers.IntegerField()


class SummaryExpenseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    date = serializers.DateField()
    description = serializers.CharField()
    amount_cents = serializers.IntegerField()
    paid_by = serializers.ListField(child=serializers.IntegerField())


class ShareSummarySerializer(serializers.Serializer):
    group = SummaryGroupSerializer()
    currency = serializers.CharField()
    total_spent_cents = serializers.IntegerField()
    per_member = SummaryMemberSerializer(many=True)
    transfers = SummaryTransferSerializer(many=True)
    recent_expenses = SummaryExpenseSerializer(many=True)


class SettlementOutSerializer(serializers.ModelSerializer):
    twin_group_name = serializers.SerializerMethodField()
    is_home_side = serializers.SerializerMethodField()

    def get_twin_group_name(self, obj) -> str | None:
        return obj.twin.group.name if obj.twin_id else None

    def get_is_home_side(self, obj) -> bool:
        if not obj.twin_id:
            return False
        mains = {obj.from_member.profile, obj.to_member.profile} - {None}
        return any(p.main_group_id == obj.group_id for p in mains)

    class Meta:
        model = Settlement
        fields = [
            "id",
            "from_member",
            "to_member",
            "amount_cents",
            "currency",
            "date",
            "notes",
            "twin",
            "twin_group_name",
            "is_home_side",
            "created_at",
        ]


class RuleOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecurringRule
        fields = [
            "id",
            "description",
            "amount_cents",
            "payer",
            "split_type",
            "split_params",
            "category",
            "frequency",
            "day_of_month",
            "month",
            "start_date",
            "next_date",
            "end_date",
            "paused",
            "paused_for",
        ]


class RuleCreateSerializer(RuleWriteSerializer):
    """066: the rule may take the place of a found payment; at most one of the two."""

    from_suggestion = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=INT_MAX,
        help_text="the suggestion's `expense`",
    )
    from_tracked = serializers.IntegerField(
        required=False, min_value=1, max_value=INT_MAX, help_text="the tracked payment's id"
    )

    class Meta(RuleWriteSerializer.Meta):
        fields = [*RuleWriteSerializer.Meta.fields, "from_suggestion", "from_tracked"]


class SubscriptionAnswerWriteSerializer(serializers.Serializer):
    expense = serializers.IntegerField(
        min_value=1, max_value=INT_MAX, help_text="the suggestion's newest payment"
    )
    action = serializers.ChoiceField(choices=["track", "dismiss"])


class DismissedPaymentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    label = serializers.CharField()


class RuleDraftSerializer(serializers.Serializer):
    """The rule form's first values; every key is one of `POST recurring/`."""

    description = serializers.CharField()
    amount_cents = serializers.IntegerField()
    payer = serializers.IntegerField(allow_null=True, help_text="null: their access ended (076)")
    split_type = serializers.ChoiceField(choices=SplitType.choices)
    split_params = serializers.DictField()
    category = serializers.IntegerField()
    frequency = serializers.ChoiceField(choices=Frequency.choices)
    day_of_month = serializers.IntegerField()
    month = serializers.IntegerField(allow_null=True)
    start_date = serializers.DateField()


class FoundPaymentSerializer(serializers.Serializer):
    label = serializers.CharField()
    frequency = serializers.ChoiceField(choices=PaymentCadence.choices)
    amount_cents = serializers.IntegerField(
        allow_null=True, help_text="newest payment, in `currency` (its original currency)"
    )
    currency = serializers.CharField()
    group_amount_cents = serializers.IntegerField(allow_null=True)
    last_date = serializers.DateField(allow_null=True)
    next_date = serializers.DateField(allow_null=True)
    per_year_cents = serializers.IntegerField(help_text="group currency")
    count = serializers.IntegerField()
    by_bank = serializers.BooleanField(
        help_text="one of the last 3 payments came from a bank import"
    )
    rule_draft = RuleDraftSerializer(allow_null=True, help_text="null for weekly")


class PaymentSuggestionSerializer(FoundPaymentSerializer):
    expense = serializers.IntegerField(help_text="newest payment; names the suggestion")
    default_action = serializers.ChoiceField(choices=["track", "rule"])
    reason = serializers.ChoiceField(choices=["", "bank", "weekly", "foreign"])


class PriceChangeSerializer(serializers.Serializer):
    old_cents = serializers.IntegerField()
    new_cents = serializers.IntegerField()
    since = serializers.DateField()
    per_year_cents = serializers.IntegerField(help_text="in the payment's original currency")


class CoveringRuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    description = serializers.CharField()
    amount_cents = serializers.IntegerField()


class TrackedPaymentSerializer(FoundPaymentSerializer):
    id = serializers.IntegerField()
    stopped = serializers.BooleanField()
    price_change = PriceChangeSerializer(allow_null=True)
    counted_by_rule = CoveringRuleSerializer(allow_null=True)


class FoundSubscriptionsSerializer(serializers.Serializer):
    currency = serializers.CharField()
    suggestions = PaymentSuggestionSerializer(many=True)
    tracked = TrackedPaymentSerializer(many=True)
    dismissed = DismissedPaymentSerializer(many=True)


class RecurringStatusSerializer(serializers.Serializer):
    last_run_at = serializers.DateTimeField(allow_null=True)


class AnalyticsLeafRowSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    cents = serializers.IntegerField()


class AnalyticsRowSerializer(AnalyticsLeafRowSerializer):
    rows = AnalyticsLeafRowSerializer(many=True, required=False)
    # compare=… (by=category)
    compare_cents = serializers.IntegerField(required=False)
    diff_cents = serializers.IntegerField(required=False)
    # by=trip
    first = serializers.DateField(required=False)
    last = serializers.DateField(required=False)
    days = serializers.IntegerField(required=False)
    per_day_cents = serializers.IntegerField(required=False)
    # by=top_expenses
    date = serializers.DateField(required=False)
    category = serializers.CharField(required=False)
    # by=subscriptions
    rule_id = serializers.IntegerField(required=False, help_text="absent for a tracked payment")
    tracked_id = serializers.IntegerField(
        required=False, help_text="a tracked payment (066); absent for a rule"
    )
    group_id = serializers.IntegerField(required=False)
    group_name = serializers.CharField(required=False)
    frequency = serializers.CharField(required=False)
    # by=top_merchants
    count = serializers.IntegerField(required=False)
    merchant = serializers.CharField(required=False)


# `from` is a Python keyword, so these classes are built with type() to keep the JSON name.
AnalyticsCompareSerializer = type(
    "AnalyticsCompareSerializer",
    (serializers.Serializer,),
    {
        "from": serializers.DateField(),
        "to": serializers.DateField(),
        "total_cents": serializers.IntegerField(),
    },
)

AnalyticsSerializer = type(
    "AnalyticsSerializer",
    (serializers.Serializer,),
    {
        "currency": serializers.CharField(),
        # null only for by=day on a group without expenses (from/to = its first/last day).
        "from": serializers.DateField(allow_null=True),
        "to": serializers.DateField(allow_null=True),
        "rows": AnalyticsRowSerializer(many=True),
        "total_cents": serializers.IntegerField(required=False),
        "per_month_cents": serializers.IntegerField(required=False, allow_null=True),
        "compare": AnalyticsCompareSerializer(required=False),
        "changes": AnalyticsRowSerializer(many=True, required=False),
        # by=day (051)
        "days": serializers.IntegerField(required=False),
        "per_day_cents": serializers.IntegerField(required=False, allow_null=True),
        "tallest": serializers.ListField(child=serializers.CharField(), required=False),
    },
)


class PersonCentsSerializer(serializers.Serializer):
    person = serializers.IntegerField()
    cents = serializers.IntegerField()


class PersonFigureSerializer(serializers.Serializer):
    person = serializers.IntegerField(help_text="member id (group) or profile id (Home)")
    label = serializers.CharField()
    color_slot = serializers.IntegerField()
    spent_cents = serializers.IntegerField()
    shared_cents = serializers.IntegerField()
    personal_cents = serializers.IntegerField()
    paid_cents = serializers.IntegerField()


class PeopleTimeRowSerializer(serializers.Serializer):
    key = serializers.CharField()
    people = PersonCentsSerializer(many=True)


class PeopleOverTimeSerializer(serializers.Serializer):
    unit = serializers.ChoiceField(choices=["day", "month"])
    rows = PeopleTimeRowSerializer(many=True)


class PeopleCategorySerializer(AnalyticsLeafRowSerializer):
    people = PersonCentsSerializer(many=True)
    diff_cents = serializers.IntegerField(allow_null=True, help_text="pair a - pair b")


class PeoplePairSerializer(serializers.Serializer):
    a = serializers.IntegerField()
    b = serializers.IntegerField()


class PeopleDifferenceSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    a_cents = serializers.IntegerField()
    b_cents = serializers.IntegerField()
    diff_cents = serializers.IntegerField()


PeopleReportSerializer = type(
    "PeopleReportSerializer",
    (serializers.Serializer,),
    {
        "currency": serializers.CharField(),
        "from": serializers.DateField(),
        "to": serializers.DateField(),
        "total_cents": serializers.IntegerField(),
        "people": PersonFigureSerializer(many=True),
        "over_time": PeopleOverTimeSerializer(),
        "categories": PeopleCategorySerializer(many=True),
        "pair": PeoplePairSerializer(allow_null=True),
        "differences": PeopleDifferenceSerializer(many=True),
    },
)


class YearReviewMonthSerializer(serializers.Serializer):
    key = serializers.CharField(help_text="YYYY-MM")
    cents = serializers.IntegerField()


YearReviewCompareSerializer = type(
    "YearReviewCompareSerializer",
    (serializers.Serializer,),
    {
        "from": serializers.DateField(),
        "to": serializers.DateField(),
        "total_cents": serializers.IntegerField(),
        "diff_cents": serializers.IntegerField(),
    },
)


class YearReviewNoCompareSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=["first_year", "starts_later", "empty"])
    first = serializers.DateField(allow_null=True, help_text="first date with spending")


class YearReviewSubscriptionsSerializer(serializers.Serializer):
    per_year_cents = serializers.IntegerField()
    count = serializers.IntegerField()


YearReviewSerializer = type(
    "YearReviewSerializer",
    (serializers.Serializer,),
    {
        "currency": serializers.CharField(),
        "years": serializers.ListField(child=serializers.IntegerField()),
        "year": serializers.IntegerField(),
        "from": serializers.DateField(),
        "to": serializers.DateField(),
        "running": serializers.BooleanField(),
        "until": serializers.DateField(help_text="running year: the last day counted"),
        "total_cents": serializers.IntegerField(),
        "per_month_cents": serializers.IntegerField(allow_null=True),
        "compare": YearReviewCompareSerializer(allow_null=True),
        "no_compare": YearReviewNoCompareSerializer(allow_null=True),
        "months": YearReviewMonthSerializer(many=True),
        "highest": YearReviewMonthSerializer(allow_null=True),
        "lowest": YearReviewMonthSerializer(allow_null=True),
        "categories": AnalyticsLeafRowSerializer(many=True),
        "grew": AnalyticsRowSerializer(many=True),
        "shrank": AnalyticsRowSerializer(many=True),
        "people": PersonFigureSerializer(many=True),
        "trips": AnalyticsRowSerializer(many=True),
        "trips_total_cents": serializers.IntegerField(),
        "top_trip": serializers.CharField(allow_null=True, help_text="key of a trips row"),
        "shops_by_money": AnalyticsRowSerializer(many=True),
        "shops_by_visits": AnalyticsRowSerializer(many=True),
        "fixed_cents": serializers.IntegerField(),
        "flexible_cents": serializers.IntegerField(),
        "subscriptions": YearReviewSubscriptionsSerializer(allow_null=True),
        "top_expenses": AnalyticsRowSerializer(many=True),
    },
)


class PlannedPaymentSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    date = serializers.DateField()
    cents = serializers.IntegerField()
    rule_id = serializers.IntegerField(allow_null=True, help_text="this or tracked_id is set")
    tracked_id = serializers.IntegerField(allow_null=True)
    group_id = serializers.IntegerField()
    group_name = serializers.CharField()
    state = serializers.ChoiceField(
        choices=["due", "late", "in_review"],
        help_text="in_review: waits in the caller's own bank review",
    )


class KnownPaymentsSerializer(serializers.Serializer):
    total_cents = serializers.IntegerField()
    rows = PlannedPaymentSerializer(many=True)


class LeftOutSerializer(serializers.Serializer):
    expense_id = serializers.IntegerField()
    label = serializers.CharField()
    date = serializers.DateField()
    cents = serializers.IntegerField()


class EverydayEstimateSerializer(serializers.Serializer):
    cents = serializers.IntegerField()
    months = serializers.ListField(child=serializers.CharField(), help_text="YYYY-MM, oldest first")
    days_left = serializers.IntegerField(help_text="after today")
    left_out = LeftOutSerializer(many=True)


class ExpectedEndSerializer(serializers.Serializer):
    cents = serializers.IntegerField(help_text="spent + known + estimate")
    low_cents = serializers.IntegerField()
    high_cents = serializers.IntegerField()


class UnansweredPaymentSerializer(serializers.Serializer):
    label = serializers.CharField()
    group_id = serializers.IntegerField()
    group_name = serializers.CharField()


LookAheadSerializer = type(
    "LookAheadSerializer",
    (serializers.Serializer,),
    {
        "currency": serializers.CharField(),
        "today": serializers.DateField(),
        "from": serializers.DateField(),
        "to": serializers.DateField(),
        "spent_cents": serializers.IntegerField(),
        "dated_later_cents": serializers.IntegerField(help_text="part of spent, after today"),
        "known": KnownPaymentsSerializer(),
        "known_end_cents": serializers.IntegerField(help_text="spent + known"),
        "estimate": EverydayEstimateSerializer(allow_null=True),
        "expected": ExpectedEndSerializer(allow_null=True, help_text="null without an estimate"),
        "usual_month_cents": serializers.IntegerField(allow_null=True),
        "unanswered": UnansweredPaymentSerializer(many=True),
    },
)


class UpcomingPaymentsSerializer(serializers.Serializer):
    currency = serializers.CharField()
    today = serializers.DateField()
    to = serializers.DateField()
    total_cents = serializers.IntegerField()
    rows = PlannedPaymentSerializer(many=True)


BUDGET_PERIODS = BudgetPeriod.values


class BudgetWriteSerializer(serializers.Serializer):
    category = StrictInt()
    amount_cents = StrictInt()
    period = serializers.ChoiceField(choices=BUDGET_PERIODS, default=BudgetPeriod.MONTHLY)
    # "me", never an id: nobody makes a budget for somebody else (071).
    person = serializers.ChoiceField(choices=["group", "me"], default="group")
    carry_over = StrictBooleanField(default=False)
    visible_to_others = StrictBooleanField(required=False)


class BudgetUpdateSerializer(serializers.Serializer):
    amount_cents = StrictInt(required=False)
    carry_over = StrictBooleanField(required=False)
    visible_to_others = StrictBooleanField(required=False)


class BudgetPersonSerializer(serializers.Serializer):
    period = serializers.ChoiceField(choices=BUDGET_PERIODS)
    person_id = serializers.IntegerField(allow_null=True, help_text="null: the whole group's")
    person_name = serializers.CharField(allow_null=True)
    mine = serializers.BooleanField(help_text="my own personal budget")
    visible_to_others = serializers.BooleanField()
    carry_over = serializers.BooleanField()


class BudgetOutSerializer(BudgetPersonSerializer):
    id = serializers.IntegerField()
    category = serializers.IntegerField()
    category_label = serializers.CharField()
    level = serializers.IntegerField()
    amount_cents = serializers.IntegerField(help_text="the limit in effect this month or year")


# ---- trips (081) ----


class TripBudgetUpdateSerializer(serializers.Serializer):
    amount_cents = StrictInt(required=False)
    visible_to_others = StrictBooleanField(required=False)


class TripBudgetSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    amount_cents = serializers.IntegerField()
    visible_to_others = serializers.BooleanField()


class TripAdvanceRowSerializer(serializers.Serializer):
    expense_id = serializers.IntegerField()
    description = serializers.CharField()
    date = serializers.DateField()
    cents = serializers.IntegerField()
    reason = serializers.ChoiceField(choices=["before_start", "category", "by_hand"])


class TripAdvanceSerializer(serializers.Serializer):
    cents = serializers.IntegerField()
    count = serializers.IntegerField()
    rows = TripAdvanceRowSerializer(many=True, help_text="the 20 largest")


class TripLocalSerializer(serializers.Serializer):
    currency = serializers.CharField()
    cents = serializers.IntegerField()


class TripDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    phase = serializers.ChoiceField(
        choices=["none", "before", "running", "open", "after"],
        help_text="none: no dates; open: running without an end date",
    )
    days_to_go = serializers.IntegerField(allow_null=True)
    days_left = serializers.IntegerField(allow_null=True, help_text="with this day")
    total_cents = serializers.IntegerField(help_text="in advance + before + today + later")
    before_cents = serializers.IntegerField(help_text="per day, dated before this day")
    today_cents = serializers.IntegerField()
    later_cents = serializers.IntegerField(help_text="per day, dated after this day")
    average_cents = serializers.IntegerField(allow_null=True, help_text="over the finished days")
    state = serializers.ChoiceField(
        choices=["ok", "over_today", "over_budget"], allow_null=True, help_text="null: no budget"
    )
    can_spend_cents = serializers.IntegerField(
        allow_null=True, help_text="still today; never negative, see over_cents"
    )
    over_cents = serializers.IntegerField(allow_null=True)
    coming_days_cents = serializers.IntegerField(
        allow_null=True, help_text="a day: from tomorrow, or on the whole trip before it starts"
    )
    plan_diff_cents = serializers.IntegerField(
        allow_null=True, help_text="+ under, − over an even plan at the start of this day"
    )
    budget_left_cents = serializers.IntegerField(allow_null=True)
    local = TripLocalSerializer(
        allow_null=True, help_text="the main figure in the currency used most in the last 3 days"
    )


class TripViewSerializer(serializers.Serializer):
    person_id = serializers.IntegerField(allow_null=True, help_text="a member; null: everyone")
    person_name = serializers.CharField(allow_null=True)
    mine = serializers.BooleanField()
    budget = TripBudgetSerializer(allow_null=True)
    advance = TripAdvanceSerializer()
    days = TripDaySerializer(many=True, help_text="the device takes the row of its own date")


class TripSerializer(serializers.Serializer):
    currency = serializers.CharField()
    start_date = serializers.DateField(allow_null=True)
    end_date = serializers.DateField(allow_null=True)
    finished_from = serializers.DateField(
        allow_null=True, help_text="finished when the device's date is this or later (082)"
    )
    views = TripViewSerializer(many=True, help_text="empty: nothing is set, so no card")


class TripPersonSerializer(serializers.Serializer):
    person = serializers.IntegerField(help_text="a member")
    label = serializers.CharField()
    color_slot = serializers.IntegerField()
    spent_cents = serializers.IntegerField()
    paid_cents = serializers.IntegerField()
    per_day_cents = serializers.IntegerField(allow_null=True)
    expense_count = serializers.IntegerField(
        help_text="expenses with a share above 0; 0 = not counted as a person of the trip"
    )


class TripTopDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    cents = serializers.IntegerField()
    advance_cents = serializers.IntegerField(help_text="the part of it paid in advance")


class TripPlannedSerializer(serializers.Serializer):
    person_id = serializers.IntegerField(allow_null=True, help_text="a member; null: everyone")
    person_name = serializers.CharField(allow_null=True)
    mine = serializers.BooleanField()
    amount_cents = serializers.IntegerField()
    spent_cents = serializers.IntegerField()
    left_cents = serializers.IntegerField(help_text="− over the budget")


TripSummarySerializer = type(
    "TripSummarySerializer",
    (serializers.Serializer,),
    {
        "currency": serializers.CharField(),
        "start_date": serializers.DateField(allow_null=True, help_text="as set by hand"),
        "end_date": serializers.DateField(allow_null=True, help_text="as set by hand"),
        "finished_from": serializers.DateField(allow_null=True),
        "first": serializers.DateField(allow_null=True, help_text="first day counted"),
        "last": serializers.DateField(allow_null=True, help_text="last day counted"),
        "days": serializers.IntegerField(allow_null=True, help_text="first to last, inclusive"),
        "from": serializers.DateField(
            allow_null=True, help_text="Insights over from … to shows the same total"
        ),
        "to": serializers.DateField(allow_null=True),
        "expense_count": serializers.IntegerField(),
        "total_cents": serializers.IntegerField(),
        "per_day_cents": serializers.IntegerField(allow_null=True),
        "people_count": serializers.IntegerField(help_text="people with a share in an expense"),
        "per_person_day_cents": serializers.IntegerField(allow_null=True),
        "advance_cents": serializers.IntegerField(),
        "on_spot_cents": serializers.IntegerField(),
        "on_spot_per_day_cents": serializers.IntegerField(allow_null=True),
        "categories": AnalyticsLeafRowSerializer(many=True),
        "people": TripPersonSerializer(many=True),
        "top_day": TripTopDaySerializer(allow_null=True),
        "top_expenses": AnalyticsRowSerializer(many=True),
        "budgets": TripPlannedSerializer(many=True, help_text="those the caller may see"),
        "settled": serializers.BooleanField(),
    },
)


class TripConvertedSerializer(serializers.Serializer):
    total_cents = serializers.IntegerField()
    per_person_day_cents = serializers.IntegerField(allow_null=True)


class TripCompareRowSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    name = serializers.CharField()
    currency = serializers.CharField()
    finished_from = serializers.DateField(allow_null=True)
    first = serializers.DateField(allow_null=True)
    last = serializers.DateField(allow_null=True)
    days = serializers.IntegerField(allow_null=True)
    people_count = serializers.IntegerField()
    total_cents = serializers.IntegerField()
    per_person_day_cents = serializers.IntegerField(allow_null=True)
    converted = TripConvertedSerializer(
        allow_null=True, help_text="in the answer's currency; null: a rate is missing"
    )


class TripCompareSerializer(serializers.Serializer):
    currency = serializers.CharField(help_text="of the main group, else EUR")
    trips = TripCompareRowSerializer(many=True)


class BudgetSuggestionMonthSerializer(serializers.Serializer):
    month = serializers.CharField(help_text="YYYY-MM")
    cents = serializers.IntegerField()


class BudgetSuggestionSerializer(serializers.Serializer):
    currency = serializers.CharField()
    months = BudgetSuggestionMonthSerializer(many=True)
    average_cents = serializers.IntegerField(allow_null=True, help_text="a month")
    suggested_cents = serializers.IntegerField(
        allow_null=True, help_text="for the period asked for; yearly = 12 months"
    )


class BudgetStatusRowSerializer(BudgetPersonSerializer):
    period_from = serializers.DateField()
    period_to = serializers.DateField()
    carried_cents = serializers.IntegerField(
        allow_null=True, help_text="left (+) or overspent (−) before; null when nothing can carry"
    )
    available_cents = serializers.IntegerField(help_text="limit + carried")
    year_passed_tenths = serializers.IntegerField(
        allow_null=True, help_text="tenths of %; the current year of a yearly budget only"
    )
    expected_cents = serializers.IntegerField(allow_null=True)
    ahead_cents = serializers.IntegerField(allow_null=True, help_text="spent − expected so far")
    budget_id = serializers.IntegerField()
    category_id = serializers.IntegerField()
    category_label = serializers.CharField()
    level = serializers.IntegerField()
    limit_cents = serializers.IntegerField()
    spent_cents = serializers.IntegerField()
    remaining_cents = serializers.IntegerField()
    over_by_cents = serializers.IntegerField()
    percent_tenths = serializers.IntegerField(
        allow_null=True, help_text="spent / available in tenths of %, floored; null: none available"
    )
    state = serializers.ChoiceField(choices=["ok", "warning", "over"])
    projected_cents = serializers.IntegerField(
        allow_null=True,
        help_text="expected end (080): the running month of a monthly budget only",
    )
    projected_over = serializers.BooleanField()
    projected_estimated = serializers.BooleanField(
        help_text="false: spent and known payments only, so the end is at least this"
    )


class BudgetStatusSerializer(serializers.Serializer):
    currency = serializers.CharField()
    month = serializers.CharField(allow_null=True, help_text="null when a year was asked for")
    year = serializers.IntegerField()
    rows = BudgetStatusRowSerializer(many=True)
