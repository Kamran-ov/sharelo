from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ledger.models import SplitType


class BankSource(models.TextChoices):
    # A subset of ledger.Source: the banks this app reads files from.
    REVOLUT = "revolut"
    WISE = "wise"
    # Every user-mapped format (042): ids `bk:<format_id>:` / `bkref:<format_id>:` (ADR 010).
    BANK = "bank"


class BankDirection(models.TextChoices):
    # `in` rows exist only for a format with "Import money in" on (060); amounts stay positive.
    OUT = "out"
    IN = "in"


class BankRowStatus(models.TextChoices):
    PENDING = "pending"
    SHARED = "shared"
    PERSONAL = "personal"
    SKIPPED = "skipped"
    # Matched to an expense someone typed by hand (040): `expense` points at it, nothing created.
    LINKED = "linked"


class PendingBankRow(models.Model):
    """One money-out row of an uploaded bank file, waiting for the review list (021).

    Never deleted: a row nobody wants becomes `skipped`, so re-uploads keep skipping it.
    """

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    uploaded_by = models.ForeignKey("ledger.Member", on_delete=models.PROTECT, related_name="+")
    source = models.CharField(max_length=20, choices=BankSource.choices)
    import_batch = models.ForeignKey(
        "ledger.ImportBatch", on_delete=models.PROTECT, related_name="bank_rows"
    )
    date = models.DateField()
    amount_cents = models.IntegerField()
    currency = models.CharField(max_length=3)
    description = models.TextField()
    merchant = models.TextField(blank=True, default="")
    external_id = models.CharField(max_length=200)
    raw = models.JSONField()
    direction = models.CharField(
        max_length=3, choices=BankDirection.choices, default=BankDirection.OUT
    )
    # The format's Hint columns for this line (060): [{"column", "value"}], read-only context.
    hints = models.JSONField(default=list, blank=True)
    # 061 (ADR 020): `payment_key` = the `bkref:<fid>:<ref>` key of any reference-read row staged
    # from 061 on ("" before, and without a reference column; such rows are found by
    # `external_id = key`). A payment paid from several balances is N part rows n/N with one
    # key; `merged` = shown and decided as one row (lead = part 1).
    payment_key = models.CharField(max_length=200, blank=True, default="")
    payment_part = models.PositiveSmallIntegerField(null=True, blank=True)
    payment_parts = models.PositiveSmallIntegerField(null=True, blank=True)
    merged = models.BooleanField(default=False)
    shop_amount_cents = models.IntegerField(null=True, blank=True)
    shop_currency = models.CharField(max_length=3, blank=True, default="")
    # 064: values of the format's skip columns that its sample never had: [{"column", "value"}].
    # The row is kept and marked, so a new kind of line never disappears into a count.
    new_values = models.JSONField(default=list, blank=True)
    # Why staging skipped the row by itself (064); "" for a person's own Skip.
    skip_reason = models.CharField(
        max_length=20, blank=True, default="", choices=[("always_skip", "always_skip")]
    )
    status = models.CharField(
        max_length=10, choices=BankRowStatus.choices, default=BankRowStatus.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # The decision made on this row (021). Kept after an Undo so a re-decision revives the same
    # expense: a soft-deleted expense still holds the row's (source, external_id).
    expense = models.ForeignKey(
        "ledger.Expense", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Preset and params as decided, read together by the "last choice" suggestion: the expense
    # keeps only cents and may be edited later, so its split_type cannot pair with these params.
    split_preset = models.CharField(max_length=20, blank=True, default="")
    split_params = models.JSONField(default=dict, blank=True)
    # The memory this row's decision fed (030). Set only by resolve_row and the 0004 backfill;
    # Undo relearns from the rows linked to the same live memory, so rows from before a Forget
    # (linked to the forgotten one) can never bring it back. No timestamp is compared.
    merchant_memory = models.ForeignKey(
        "ledger.MerchantMemory",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="bank_rows",
    )
    # When resolve_row last decided this row; "newest decision" orders by it, because an edit
    # on the expense screen moves the expense's updated_at (plan review round 3).
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # The only duplicate guard: staging inserts with ON CONFLICT DO NOTHING against it.
            models.UniqueConstraint(
                fields=["source", "external_id", "group"], name="uniq_bankrow_source_extid_group"
            ),
            models.CheckConstraint(condition=Q(amount_cents__gt=0), name="bankrow_amount_positive"),
            models.CheckConstraint(
                condition=Q(status__in=BankRowStatus.values), name="bankrow_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(source__in=BankSource.values), name="bankrow_source_valid"
            ),
            models.CheckConstraint(
                condition=Q(direction__in=BankDirection.values), name="bankrow_direction_valid"
            ),
            # One hand-typed expense stands for at most one money-out bank row (040); the service
            # locks the expense first, this is the backstop for a race beyond it. Refunds (`in`
            # rows, 060) may link to a purchase that already has one, several times. Parts 2..N
            # of a MERGED payment (061) share their lead's link; a split part stays guarded.
            models.UniqueConstraint(
                fields=["expense"],
                condition=Q(status="linked", direction="out")
                & (Q(payment_part__isnull=True) | Q(payment_part=1) | Q(merged=False)),
                name="uniq_bankrow_linked_expense_061",
            ),
            models.CheckConstraint(
                condition=(
                    Q(payment_part__isnull=True) & Q(payment_parts__isnull=True) & Q(merged=False)
                )
                | (
                    ~Q(payment_key="")
                    # NULL passes a CHECK, so the second shape names its columns NOT NULL.
                    & Q(payment_part__isnull=False)
                    & Q(payment_parts__isnull=False)
                    & Q(payment_parts__gte=2)
                    & Q(payment_part__gte=1)
                    & Q(payment_part__lte=F("payment_parts"))
                ),
                name="bankrow_payment_part_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["group", "payment_key"], name="bankrow_group_payment_key"),
        ]


class BankRowDraft(models.Model):
    """What the uploader changed on a pending row before Import (064). Null = as suggested, so an
    untouched field keeps following the suggestion. Deleted in the transaction that decides the
    row; private because its row is."""

    row = models.OneToOneField(PendingBankRow, on_delete=models.CASCADE, related_name="draft")
    include = models.BooleanField(null=True, blank=True)
    category = models.ForeignKey(
        "ledger.Category", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    description = models.CharField(max_length=300, null=True, blank=True)  # "" = emptied by hand
    decision = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        choices=[("shared", "shared"), ("personal", "personal"), ("skip", "skip")],
    )
    remember = models.BooleanField(null=True, blank=True)
    # The flag on screen when the row was ticked (`review.Suggestion.flag_key`): Include counts
    # as "add anyway" for that flag only, never for one that appeared later.
    seen_flag = models.CharField(max_length=30, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class LiveShopRuleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class RuleAction(models.TextChoices):
    ADD = "add"
    # Always skip this shop (064): matched on the whole shop, never on a part (ADR 022).
    SKIP = "skip"


class ShopRule(models.Model):
    """Merchant text → category and split, so the review list can pre-fill a bank row (021), or
    → always skip (064; no category, no split)."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="shop_rules")
    match_text = models.CharField(max_length=200)
    action = models.CharField(max_length=10, choices=RuleAction.choices, default=RuleAction.ADD)
    category = models.ForeignKey(
        "ledger.Category", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    preset = models.CharField(max_length=20, choices=SplitType.choices, blank=True)
    params = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey("ledger.Member", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveShopRuleManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # One live rule per text per group, so "remember" can create-or-update.
            models.UniqueConstraint(
                Lower("match_text"),
                "group",
                condition=Q(deleted_at__isnull=True),
                name="uniq_shoprule_group_text",
            ),
            models.CheckConstraint(condition=~Q(match_text=""), name="shoprule_text_not_empty"),
            models.CheckConstraint(
                condition=(Q(action="add") & Q(category__isnull=False) & ~Q(preset=""))
                | (Q(action="skip") & Q(category__isnull=True) & Q(preset="")),
                name="shoprule_action_shape",
            ),
        ]


class LiveOwnAccountNameManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class OwnAccountName(models.Model):
    """One of a person's own names or account numbers as a bank writes it (064). Read only for
    that person's own rows: a partner's payment to me is a real payment."""

    owner = models.ForeignKey(
        "accounts.Profile", on_delete=models.CASCADE, related_name="own_account_names"
    )
    text = models.CharField(max_length=100)
    key = models.CharField(max_length=400)  # importers.banks.own_names.own_key(text)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveOwnAccountNameManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "key"],
                condition=Q(deleted_at__isnull=True),
                name="uniq_ownaccountname_owner_key",
            ),
            models.CheckConstraint(condition=~Q(key=""), name="ownaccountname_key_not_empty"),
        ]


class LiveBankFormatManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class BankFormat(models.Model):
    """One person's mapping of one bank's export (042, per profile since 060, ADR 019).

    Picked explicitly at import; there are no built-in formats. `pk` is the `format_id` inside
    row ids (ADR 010): never reused, so formats are only ever soft-deleted (or go with the
    account, ADR 012), and editing a format keeps its pk.
    """

    owner = models.ForeignKey(
        "accounts.Profile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bank_formats",
    )
    name = models.CharField(max_length=60)
    file_type = models.CharField(
        max_length=4, choices=[("csv", "CSV"), ("xlsx", "XLSX")], default="csv"
    )
    # Header cells as written in the sample (blanks dropped), for the UI and the mismatch check.
    columns = models.JSONField()
    # sha256 of the sorted set of normalised header names: how the header line is found.
    header_fingerprint = models.CharField(max_length=64)
    # Column names inside are normalised (`common.normalise_header`); see formats.clean_mapping.
    mapping = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveBankFormatManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # Only the migration leaves a format without an owner, and only a deleted one.
            models.CheckConstraint(
                condition=Q(owner__isnull=False) | Q(deleted_at__isnull=False),
                name="bankformat_live_has_owner",
            ),
        ]


class BankUpload(models.Model):
    """Which format read a staged batch, and what it skipped (060). One per batch."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    batch = models.OneToOneField(
        "ledger.ImportBatch", on_delete=models.PROTECT, related_name="bank_upload"
    )
    format = models.ForeignKey(
        BankFormat, on_delete=models.SET_NULL, null=True, blank=True, related_name="uploads"
    )
    # reason -> lines: "money_in", "zero", "status:<VALUE>", "direction:<VALUE>",
    # "identical_line" (061), "column:<Column>: <VALUE>" (064).
    skipped = models.JSONField(default=dict, blank=True)
    # Lines that were another part of a payment staged before (061): staged as their own row.
    joined_earlier = models.IntegerField(default=0)
    # Rows staged straight into Skipped by an always-skip rule (064).
    always_skipped = models.IntegerField(default=0)
    # Who uploaded (061), so the review list can show "my last upload" after a reload. Null on
    # uploads from before 061.
    uploaded_by = models.ForeignKey(
        "ledger.Member", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )


class SplitwisePersonMap(models.Model):
    """Who a Splitwise person was matched to in the owner's last import (050, ADR 015).

    A preference, not a ledger row: overwritten in place, never soft-deleted. It goes only with
    an account delete — the owner's own rows, and rows pointing at a deleted person."""

    owner = models.ForeignKey("accounts.Profile", on_delete=models.CASCADE, related_name="+")
    # "id:<splitwise user id>" (API route) or "name:<folded Splitwise name>" (CSV route).
    sw_key = models.CharField(max_length=200)
    profile = models.ForeignKey(
        "accounts.Profile", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    placeholder_name = models.CharField(max_length=100, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "sw_key"], name="sw_person_map_one_per_key"),
            models.CheckConstraint(
                condition=(Q(profile__isnull=False) & Q(placeholder_name=""))
                | (Q(profile__isnull=True) & ~Q(placeholder_name="")),
                name="sw_person_map_one_target",
            ),
        ]
