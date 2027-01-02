import secrets
import uuid

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models import F, Q

from .errors import LedgerError
from .search import SearchText


def new_share_token() -> str:
    return secrets.token_urlsafe(16)


def counts_for_field(**options) -> models.ForeignKey:
    """The account whose limit a row counts for (084, ADR 039); written once, in no answer of the
    API. The profile and not the member, so leaving a group does not set a count back."""
    return models.ForeignKey(
        "accounts.Profile",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        **options,
    )


class GroupKind(models.TextChoices):
    """What a group is for (056): the default comes from `services.groups.default_kind`."""

    HOME = "home"
    TRIP = "trip"
    OTHER = "other"


class Group(models.Model):
    name = models.CharField(max_length=200)
    currency = models.CharField(max_length=3)
    share_token = models.CharField(max_length=40, unique=True, default=new_share_token)
    created_at = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=10, choices=GroupKind.choices, default=GroupKind.OTHER)
    # A trip's first and last day (081), set by hand; read only while `kind` is trip.
    trip_start = models.DateField(null=True, blank=True)
    trip_end = models.DateField(null=True, blank=True)
    # Pantry & meals (093): shows the shopping list. Its tables are in the app `pantry`;
    # switching off hides them and deletes nothing.
    pantry_on = models.BooleanField(default=False)
    # Whose limit of groups it counts for, and whose limits its guests use (084, ADR 039). Null:
    # from before 084, or that account was deleted. Says nothing about rights in the group.
    created_by = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            # `trip_start__isnull` is spelled out: a comparison with NULL passes a CHECK.
            models.CheckConstraint(
                condition=Q(trip_end__isnull=True)
                | Q(trip_start__isnull=False, trip_end__gte=F("trip_start")),
                name="group_trip_end_after_start",
            ),
        ]


class Member(models.Model):
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="members")
    display_name = models.CharField(max_length=100)
    # NULL profile = guest; guest shares never roll into anyone's Home analytics.
    profile = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # Set the moment anyone (guest session or profile) takes this member; cleared only by
    # `release_guest`. Set for profile members too, so a deleted profile (SET_NULL above) leaves
    # a "guest" nobody holds instead of a name anyone with the link could take over.
    guest_claimed_at = models.DateTimeField(null=True, blank=True)
    # Somebody ended this person's access (067, ADR 025): the name and its money stay, nobody can
    # hold or claim it. Needed for guests: their session carries the member id, and a claimed
    # member without a profile is exactly what a valid guest looks like.
    access_ended_at = models.DateTimeField(null=True, blank=True)

    @property
    def claim_state(self) -> str:
        if self.access_ended_at is not None:
            return "ended"
        if self.profile_id is not None:
            return "joined"
        return "guest" if self.guest_claimed_at is not None else "unclaimed"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group", "display_name"], name="uniq_member_group_display_name"
            ),
            models.UniqueConstraint(
                fields=["group", "profile"],
                condition=Q(profile__isnull=False),
                name="uniq_member_group_profile",
            ),
        ]


class GroupPreference(models.Model):
    """One person's own view of one group (056). `hidden_at` NULL = shown; unhiding clears it,
    nothing is deleted. Whether a hidden group is still hidden is computed per read
    (`services/group_list.py`): any activity after `hidden_at` brings it back."""

    profile = models.ForeignKey("accounts.Profile", on_delete=models.CASCADE, related_name="+")
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="+")
    hidden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "group"], name="uniq_group_preference")
        ]


class GroupLink(models.Model):
    """`profile` feeds `sub_group` into `main_group`; `active=False` unlinks, never deletes."""

    profile = models.ForeignKey("accounts.Profile", on_delete=models.CASCADE, related_name="+")
    sub_group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="+")
    main_group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="+")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "sub_group"], name="uniq_link_profile_sub"),
            models.CheckConstraint(
                condition=~Q(sub_group=F("main_group")), name="link_sub_not_main"
            ),
        ]


class Category(models.Model):
    """Two levels. `is_default` = the shipped (Splitwise) tree everyone sees; otherwise the row
    belongs to a household = `owner`, a main group (058, ADR 018). A household row whose owner
    was purged (account deletion) keeps `owner` NULL: an orphan nobody can pick, kept because
    surviving expenses may still be filed under it. Visibility lives in `services/categories.py`.
    """

    name = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    is_default = models.BooleanField(default=False)
    owner = models.ForeignKey(
        Group, null=True, blank=True, on_delete=models.SET_NULL, related_name="own_categories"
    )
    # Own categories only: hidden from pickers, still the label of every row that has it.
    archived_at = models.DateTimeField(null=True, blank=True)
    # Blank = derived as before 058 (parent's icon, neutral tile); values: categories.ICONS/COLORS.
    icon = models.CharField(max_length=20, blank=True, default="")
    color = models.CharField(max_length=20, blank=True, default="")

    class Meta:
        constraints = [
            # nulls_distinct=False: two root categories with the same name are rejected too.
            models.UniqueConstraint(
                fields=["parent", "name"],
                condition=Q(is_default=True),
                name="uniq_default_category_name",
                nulls_distinct=False,
            ),
            models.UniqueConstraint(
                fields=["owner", "parent", "name"],
                condition=Q(owner__isnull=False),
                name="uniq_household_category_name",
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(owner__isnull=True),
                name="category_default_has_no_owner",
            ),
        ]

    def check_depth(self) -> None:
        """Max depth 2. A CHECK constraint cannot span rows, so the guard lives here.

        Bounded on purpose: a parent must itself be a root, which also rejects self-parents
        and cycles without walking the tree.
        """
        if self.parent_id is None:
            return
        if self.pk is not None and self.parent_id == self.pk:
            raise LedgerError("category_depth", "a category cannot be its own parent")
        if self.parent.parent_id is not None:
            raise LedgerError("category_depth", "categories are two levels deep at most")
        if self.pk is not None and self.children.exists():
            raise LedgerError("category_depth", "a category with children must stay a root")

    def clean(self) -> None:
        self.check_depth()

    def save(self, *args, **kwargs) -> None:
        self.check_depth()
        super().save(*args, **kwargs)


class CategoryPreference(models.Model):
    """A household hides a DEFAULT category from its pickers (058); own ones are archived on the
    row itself. `hidden_at` NULL = shown again; nothing is deleted on unhide."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="+")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="+")
    hidden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "category"], name="uniq_category_preference")
        ]


class ImportBatch(models.Model):
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="import_batches")
    source = models.CharField(max_length=20)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    label = models.CharField(max_length=200, blank=True)
    rows_seen = models.IntegerField(default=0)
    rows_created = models.IntegerField(default=0)
    rows_skipped = models.IntegerField(default=0)
    # Bank uploads only (041): SHA-256 of the uploaded bytes, "" elsewhere, and the upload's
    # optional start date. Together they decide "this file was already uploaded" (UX only:
    # the unique (source, external_id, group) on bank rows stays the duplicate guard).
    file_sha256 = models.CharField(max_length=64, blank=True, default="")
    from_date = models.DateField(null=True, blank=True)
    # Splitwise API imports only (046): which Splitwise group the batch came from, so the import
    # page can say "imported before into <group>". UX only; (source, external_id) stays the guard.
    splitwise_group_id = models.BigIntegerField(null=True, blank=True)
    counts_for = counts_for_field()

    class Meta:
        indexes = [models.Index(fields=["group", "file_sha256"], name="importbatch_group_sha")]


class SplitType(models.TextChoices):
    EQUAL = "equal"
    PERSONAL = "personal"
    FULL_FOR_OTHER = "full_for_other"
    PERCENTAGE = "percentage"
    EXACT = "exact"
    SHARES = "shares"


class Source(models.TextChoices):
    MANUAL = "manual"
    SPLITWISE = "splitwise"
    REVOLUT = "revolut"
    WISE = "wise"
    # Any bank read through a user-mapped BankFormat (042); the format is in the external id.
    BANK = "bank"
    RECURRING = "recurring"


class Frequency(models.TextChoices):
    MONTHLY = "monthly"
    YEARLY = "yearly"


class ActiveRuleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class RecurringRule(models.Model):
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="recurring_rules")
    description = models.CharField(max_length=300)
    amount_cents = models.IntegerField()
    payer = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="+")
    split_type = models.CharField(max_length=20, choices=SplitType.choices)
    # Same shape as CategoryDefault.split_params.
    split_params = models.JSONField(default=dict, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    day_of_month = models.SmallIntegerField()
    month = models.SmallIntegerField(null=True, blank=True)
    start_date = models.DateField()
    next_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    paused = models.BooleanField(default=False)
    # The app paused the rule because it needs this person, whose access ended (076, ADR 032).
    # Cleared when somebody resumes it, or says that it stays paused.
    paused_for = models.ForeignKey(
        Member, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveRuleManager()
    all_objects = models.Manager()

    class Meta:
        # Expense.recurring_rule must still resolve after the rule is soft-deleted.
        base_manager_name = "all_objects"
        constraints = [
            models.CheckConstraint(condition=Q(amount_cents__gt=0), name="rule_amount_positive"),
            models.CheckConstraint(
                condition=Q(day_of_month__gte=1, day_of_month__lte=31), name="rule_day_in_range"
            ),
            models.CheckConstraint(
                condition=(Q(frequency="monthly", month__isnull=True))
                | Q(frequency="yearly", month__gte=1, month__lte=12),
                name="rule_month_matches_frequency",
            ),
        ]


class CategoryDefault(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="category_defaults")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="+")
    split_type = models.CharField(max_length=20, choices=SplitType.choices, default=SplitType.EQUAL)
    # JSON, so object keys are strings; split_for_preset normalises them back to int.
    split_params = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["group", "category"], name="uniq_category_default")
        ]


class ActiveExpenseManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Expense(models.Model):
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="expenses")
    description = models.CharField(max_length=300)
    amount_cents = models.IntegerField()
    currency = models.CharField(max_length=3)
    original_amount_cents = models.IntegerField()
    original_currency = models.CharField(max_length=3)
    rate_used = models.DecimalField(max_digits=18, decimal_places=8, null=True, blank=True)
    date = models.DateField()
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="expenses")
    split_type = models.CharField(max_length=20, choices=SplitType.choices)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    external_id = models.CharField(max_length=200, null=True, blank=True)
    import_batch = models.ForeignKey(
        ImportBatch, null=True, blank=True, on_delete=models.PROTECT, related_name="expenses"
    )
    recurring_rule = models.ForeignKey(
        RecurringRule, null=True, blank=True, on_delete=models.PROTECT, related_name="expenses"
    )
    notes = models.TextField(blank=True)
    # Whether a trip counts it per day (081); null = decided by date and category
    # (`services.trips.counts_per_day`).
    per_day = models.BooleanField(null=True, blank=True)
    # `merchants.merchant_key(description)`, written only by create_expense/update_expense (032).
    # Derived text for the indexed `merchant=` filter and search; not money, not a balance.
    merchant_key = models.CharField(max_length=300, blank=True, default="")
    # Typed expenses only; the index below serves it.
    counts_for = counts_for_field(db_index=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveExpenseManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        indexes = [
            # Needs the SQL functions of migration 0012; see ledger/search.py.
            GinIndex(OpClass(SearchText(), name="gin_trgm_ops"), name="expense_search_trgm"),
            models.Index(fields=["group", "merchant_key"], name="expense_group_merchant"),
            models.Index(fields=["counts_for", "created_at"], name="expense_counts_for_day"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount_cents__gt=0), name="expense_amount_positive"),
            # Not filtered by deleted_at: a soft-deleted row still blocks re-import of its id.
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=Q(external_id__isnull=False),
                name="uniq_expense_source_external_id",
            ),
        ]


class ExpensePayer(models.Model):
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="payers")
    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="+")
    paid_cents = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["expense", "member"], name="uniq_payer_expense_member"),
            models.CheckConstraint(condition=Q(paid_cents__gte=0), name="payer_paid_nonnegative"),
        ]


class ExpenseSplit(models.Model):
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="splits")
    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="+")
    owed_cents = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["expense", "member"], name="uniq_split_expense_member"),
            models.CheckConstraint(condition=Q(owed_cents__gte=0), name="split_owed_nonnegative"),
        ]


class ReceiptKind(models.TextChoices):
    PHOTO = "photo"
    PDF = "pdf"


class LiveReceiptManager(models.Manager):
    """Receipts nobody removed. Whether the expense is live is the reader's own check."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Receipt(models.Model):
    """One photo or PDF of an expense (070, ADR 028). The bytes are a file in RECEIPTS_DIR, named by
    `file_name` and never changed. A row goes only together with its file (`receipts.erase_due`).
    """

    # The address. The number of the row and the file name are never shown to anybody.
    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    # NULL only after the expense was purged with its group (ADR 012): the file is then due.
    expense = models.ForeignKey(
        Expense, null=True, on_delete=models.SET_NULL, related_name="receipts"
    )
    kind = models.CharField(max_length=10, choices=ReceiptKind.choices)
    file_name = models.CharField(max_length=60, unique=True)
    bytes = models.IntegerField()
    sha256 = models.CharField(max_length=64)
    width = models.IntegerField(null=True)  # NULL for a PDF
    height = models.IntegerField(null=True)
    # Made on the device for each chosen file, so a repeated upload is recognised.
    upload_id = models.UUIDField()
    counts_for = counts_for_field()
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveReceiptManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # Within one expense only: the same id elsewhere is another upload and tells nothing.
            models.UniqueConstraint(
                fields=["expense", "upload_id"],
                condition=Q(deleted_at__isnull=True),
                name="uniq_live_receipt_upload",
            ),
        ]


class ActiveSettlementManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Settlement(models.Model):
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="settlements")
    from_member = models.ForeignKey(
        Member, on_delete=models.PROTECT, related_name="settlements_out"
    )
    to_member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="settlements_in")
    amount_cents = models.IntegerField()
    currency = models.CharField(max_length=3)
    date = models.DateField()
    notes = models.TextField(blank=True)
    twin = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    external_id = models.CharField(max_length=200, null=True, blank=True)
    import_batch = models.ForeignKey(
        ImportBatch, null=True, blank=True, on_delete=models.PROTECT, related_name="settlements"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveSettlementManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_cents__gt=0), name="settlement_amount_positive"
            ),
            models.CheckConstraint(
                condition=~Q(from_member=F("to_member")), name="settlement_distinct_members"
            ),
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=Q(external_id__isnull=False),
                name="uniq_settlement_source_external_id",
            ),
        ]


class RateSource(models.TextChoices):
    """Where a stored rate came from; precedence ecb > secondary > manual (ADR 014). Fixed euro
    conversion rates are never stored: `rates.EURO_CONVERSION_RATES` is their only copy."""

    ECB = "ecb"
    SECONDARY = "secondary"
    MANUAL = "manual"


class ExchangeRate(models.Model):
    """Units of `currency` per 1 EUR. EUR itself is never stored. Reference data shared by every
    group: a `manual` row answers every group's lookup on its own date only."""

    date = models.DateField()
    currency = models.CharField(max_length=3)
    rate_to_eur = models.DecimalField(max_digits=18, decimal_places=8)
    source = models.CharField(max_length=10, choices=RateSource.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["date", "currency"], name="uniq_rate_date_currency"),
            models.CheckConstraint(condition=Q(rate_to_eur__gt=0), name="exchange_rate_positive"),
        ]


class JobRun(models.Model):
    """When a scheduled job last ran, and how it went; one row per job name."""

    name = models.CharField(max_length=50, unique=True)
    last_run_at = models.DateTimeField()
    # Null: the job does not say (run_daily, send_notifications). The summary is shown on the
    # operator page and in a push, so it holds no amounts and no names (068).
    ok = models.BooleanField(null=True)
    summary = models.CharField(max_length=300, default="", blank=True)


class ActiveBudgetManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class BudgetPeriod(models.TextChoices):
    MONTHLY = "monthly"
    YEARLY = "yearly"


class Budget(models.Model):
    """A monthly or yearly limit on one category of a main group (tickets 029, 071).

    The limit itself lives only in `BudgetLimit` (one row per period it changed), so there is
    one stored copy of it; what was spent is always computed from expenses, never stored.

    `owner` null = the whole group's. A personal budget is private to its owner unless
    `visible_to_others`: never read this table without `services.budgets.visible` (ADR 029).
    """

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="budgets")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    period = models.CharField(
        max_length=10, choices=BudgetPeriod.choices, default=BudgetPeriod.MONTHLY
    )
    # CASCADE: a personal budget is private data and goes with the account (ADR 012).
    owner = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    visible_to_others = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveBudgetManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # Only live budgets: a deleted one keeps its history and can be created again.
            # Two constraints, because a null owner is never equal to another null.
            models.UniqueConstraint(
                fields=["group", "category", "period"],
                condition=Q(deleted_at__isnull=True, owner__isnull=True),
                name="uniq_live_group_budget",
            ),
            models.UniqueConstraint(
                fields=["group", "category", "period", "owner"],
                condition=Q(deleted_at__isnull=True, owner__isnull=False),
                name="uniq_live_personal_budget",
            ),
            models.CheckConstraint(
                condition=Q(visible_to_others=False) | Q(owner__isnull=False),
                name="budget_only_personal_is_shared",
            ),
        ]


class BudgetLimit(models.Model):
    """The limit of a budget from `valid_from` until the next row: the 1st of a month, for a
    yearly budget always 1 January. Carry over has the same history as the amount (071)."""

    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name="limits")
    valid_from = models.DateField()
    amount_cents = models.IntegerField()
    carry_over = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["budget", "valid_from"], name="uniq_budget_limit_month"
            ),
            models.CheckConstraint(
                condition=Q(amount_cents__gt=0), name="budget_limit_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(valid_from__day=1), name="budget_limit_starts_on_first"
            ),
        ]


class TripBudget(models.Model):
    """What a trip may cost (081, ADR 036): one amount for the whole trip.

    `owner` null = the whole group's. A personal one is private to its owner unless
    `visible_to_others`: never read this table without `services.trips.visible`. The owner is an
    account, not a member: a guest's name can be freed and taken by somebody else.
    """

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="trip_budgets")
    owner = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    amount_cents = models.IntegerField()
    visible_to_others = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        "accounts.Profile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveBudgetManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            models.UniqueConstraint(
                fields=["group"],
                condition=Q(deleted_at__isnull=True, owner__isnull=True),
                name="uniq_live_group_trip_budget",
            ),
            models.UniqueConstraint(
                fields=["group", "owner"],
                condition=Q(deleted_at__isnull=True, owner__isnull=False),
                name="uniq_live_personal_trip_budget",
            ),
            models.CheckConstraint(
                condition=Q(amount_cents__gt=0), name="trip_budget_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(visible_to_others=False) | Q(owner__isnull=False),
                name="trip_budget_only_personal_is_shared",
            ),
        ]


class LiveMerchantMemoryManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class MerchantMemory(models.Model):
    """What this group last chose for a shop (ticket 030), keyed by `merchant_key`.

    Choices only, never money: it pre-fills a bank row or a manual expense, nothing reads it to
    compute a balance or a total. Forget sets `deleted_at`; the next decision starts a new row.
    """

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="merchant_memories")
    merchant_key = models.CharField(max_length=200)
    # Same length as Expense.description: this text becomes an expense description.
    description = models.CharField(max_length=300)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    preset = models.CharField(max_length=20, choices=SplitType.choices)
    params = models.JSONField(default=dict, blank=True)
    times_used = models.PositiveIntegerField(default=1)
    last_used_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveMerchantMemoryManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            models.UniqueConstraint(
                fields=["group", "merchant_key"],
                condition=Q(deleted_at__isnull=True),
                name="uniq_merchantmemory_group_key",
            ),
            models.CheckConstraint(
                condition=~Q(merchant_key=""), name="merchantmemory_key_not_empty"
            ),
            models.CheckConstraint(
                condition=Q(times_used__gte=1), name="merchantmemory_times_used_positive"
            ),
        ]


class PaymentCadence(models.TextChoices):
    """How often a found payment repeats (066). Wider than `Frequency`: no weekly rules exist."""

    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class AnswerStatus(models.TextChoices):
    TRACKED = "tracked"
    DISMISSED = "dismissed"
    RULE = "rule"


class LiveSubscriptionAnswerManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class SubscriptionAnswer(models.Model):
    """What a group answered about a found recurring payment (066, ADR 023).

    The anchor (`currency`, `frequency`, `first_date`, `first_cents`) only says WHICH payments are
    meant. Newest amount, next date, price change and yearly cost are computed on every read by
    `services/recurring_finder.py`; nothing here is a total. A dismissal has no anchor: it
    covers the whole shop, so the next price rise cannot bring the suggestion back.
    """

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="subscription_answers")
    merchant_key = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=AnswerStatus.choices)
    # An answer whose rule was deleted is ignored: its payments may be suggested again.
    rule = models.ForeignKey(
        RecurringRule, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    label = models.CharField(max_length=300)
    currency = models.CharField(max_length=3, blank=True, default="")
    frequency = models.CharField(
        max_length=10, choices=PaymentCadence.choices, blank=True, default=""
    )
    first_date = models.DateField(null=True, blank=True)
    first_cents = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveSubscriptionAnswerManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            models.UniqueConstraint(
                fields=["group", "merchant_key"],
                condition=Q(deleted_at__isnull=True, status="dismissed"),
                name="uniq_dismissed_subscription_key",
            ),
            models.CheckConstraint(
                condition=~Q(merchant_key=""), name="subscriptionanswer_key_not_empty"
            ),
            models.CheckConstraint(
                condition=Q(status="rule", rule__isnull=False)
                | (Q(rule__isnull=True) & ~Q(status="rule")),
                name="subscriptionanswer_rule_matches_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    status="dismissed",
                    currency="",
                    frequency="",
                    first_date__isnull=True,
                    first_cents__isnull=True,
                )
                | (
                    Q(status__in=["tracked", "rule"], first_date__isnull=False, first_cents__gt=0)
                    & ~Q(currency="")
                    & ~Q(frequency="")
                ),
                name="subscriptionanswer_anchor_matches_status",
            ),
        ]
