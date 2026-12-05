from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from ledger.models import SplitType


class BankSource(models.TextChoices):
    # A subset of ledger.Source: the banks this app reads files from.
    REVOLUT = "revolut"
    WISE = "wise"
    # Every user-mapped format (042): ids `bk:<format_id>:` / `bkref:<format_id>:` (ADR 010).
    BANK = "bank"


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
            # One hand-typed expense stands for at most one bank row (040); the service locks the
            # expense first, this is the backstop for a race beyond it.
            models.UniqueConstraint(
                fields=["expense"],
                condition=Q(status="linked"),
                name="uniq_bankrow_linked_expense",
            ),
        ]


class LiveShopRuleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class ShopRule(models.Model):
    """Merchant text → category and split, so the review list can pre-fill a bank row (021)."""

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="shop_rules")
    match_text = models.CharField(max_length=200)
    category = models.ForeignKey("ledger.Category", on_delete=models.PROTECT, related_name="+")
    preset = models.CharField(max_length=20, choices=SplitType.choices)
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
        ]


class LiveBankFormatManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class BankFormat(models.Model):
    """A user's mapping of one bank's CSV (042), recognised later by its header set (ADR 011).

    `pk` is the `format_id` inside row ids (ADR 010): never reused, so formats are only ever
    soft-deleted, and editing a format keeps its pk.
    """

    group = models.ForeignKey("ledger.Group", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=60)
    # Header cells as written in the file (blanks dropped), for the UI and the near match.
    columns = models.JSONField()
    # sha256 of the sorted set of normalised header names.
    header_fingerprint = models.CharField(max_length=64)
    # Column names inside are normalised (`common.normalise_header`); see formats.spec_from_mapping.
    mapping = models.JSONField()
    created_by = models.ForeignKey("ledger.Member", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = LiveBankFormatManager()
    all_objects = models.Manager()

    class Meta:
        base_manager_name = "all_objects"
        constraints = [
            # One live format per header set per group, so recognition is never ambiguous.
            models.UniqueConstraint(
                fields=["group", "header_fingerprint"],
                condition=Q(deleted_at__isnull=True),
                name="uniq_live_bankformat_fingerprint",
            ),
        ]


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
