from django.conf import settings
from django.db import models


class Profile(models.Model):
    """One person across every group; their per-group identity is `ledger.Member`."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    display_name = models.CharField(max_length=100)
    main_group = models.ForeignKey(
        "ledger.Group", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    google_sub = models.CharField(max_length=255, null=True, blank=True)
    # Set by the verify link or a Google sign-in; unverified users use the app normally.
    email_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["google_sub"],
                condition=models.Q(google_sub__isnull=False),
                name="uniq_profile_google_sub",
            )
        ]


class EmailRequestKind(models.TextChoices):
    RESET = "reset"
    VERIFY = "verify"


class EmailRequest(models.Model):
    """One accepted request to mail an inbox, kept one hour for the 5-per-hour limits.
    In Postgres, not the cache: the cache is per gunicorn worker and lost on deploy."""

    kind = models.CharField(max_length=10, choices=EmailRequestKind.choices)
    # sha256 of the normalized email: no plain addresses of people without an account.
    email_hash = models.CharField(max_length=64)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["kind", "email_hash", "created_at"], name="emailreq_kind_email"),
            models.Index(fields=["kind", "ip", "created_at"], name="emailreq_kind_ip"),
        ]
