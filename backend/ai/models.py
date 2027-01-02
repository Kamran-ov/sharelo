"""The connection to Claude (095, ADR 043): what it cost and who agreed. Never what was asked or
answered: that belongs to the part of the app that asked."""

from django.db import models
from django.db.models import Q


class CallState(models.TextChoices):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class AiCall(models.Model):
    """One request to Claude. Written before it goes out, with the highest cost it can have, so
    that requests at the same moment cannot pass the limit together (`spending.py`).

    Money here is whole nano-dollars, a billionth of a dollar: one token of Haiku costs 100."""

    # Null once the account is deleted: the month's sum must stay right.
    profile = models.ForeignKey(
        "accounts.Profile", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    purpose = models.CharField(max_length=20)
    model = models.CharField(max_length=60)
    state = models.CharField(max_length=7, choices=CallState.choices, default=CallState.RUNNING)
    highest_nano = models.BigIntegerField()
    cost_nano = models.BigIntegerField()  # `highest_nano` until the real cost is known
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
    outcome = models.CharField(max_length=40, blank=True, default="")
    retry = models.BooleanField(default=False)  # does not count for the day
    created_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(cost_nano__gte=0, highest_nano__gt=0), name="aicall_cost_not_negative"
            )
        ]


class AiConsent(models.Model):
    """One row per agreement, kept when it is taken back: it shows that and when somebody agreed."""

    profile = models.ForeignKey(
        "accounts.Profile", on_delete=models.CASCADE, related_name="ai_consents"
    )
    version = models.IntegerField()
    agreed_at = models.DateTimeField()
    taken_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "version"],
                condition=Q(taken_back_at__isnull=True),
                name="uniq_aiconsent_in_force",
            )
        ]
