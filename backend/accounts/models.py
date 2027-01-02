from django.conf import settings
from django.db import models


class NoLimits(models.TextChoices):
    NONE = "", "limits apply"
    BEFORE_084 = "before_084"
    OPERATOR = "operator"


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
    # Stamped by every applied email change and carried in the change link (043), so a link
    # dies once any change applies, even after a round trip A→B→A.
    email_changed_at = models.DateTimeField(null=True, blank=True)
    # Push preferences (ticket 033), per person across devices; weekly is opt-in.
    notify_expenses = models.BooleanField(default=True)
    notify_payments = models.BooleanField(default=True)
    notify_weekly = models.BooleanField(default=False)
    notify_budgets = models.BooleanField(default=True)
    notify_prices = models.BooleanField(default=True)  # a tracked subscription's price (066)
    notify_reminders = models.BooleanField(default=True)  # an open payment (083)
    created_at = models.DateTimeField(auto_now_add=True)
    # Why this account has no limits, needs no confirmed address and is never cleaned up (084).
    # `before_084` is written by migration 0013 only; the operator can give or take `operator`.
    no_limits = models.CharField(
        max_length=12, choices=NoLimits.choices, blank=True, default=NoLimits.NONE
    )
    # When the mail before a clean-up went out; set only when sending worked (084).
    clean_up_reminded_at = models.DateTimeField(null=True, blank=True)
    # The operator lets this account use Claude, which costs the operator money (095). Nobody has
    # it by default, the operator's own account included.
    ai_allowed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["google_sub"],
                condition=models.Q(google_sub__isnull=False),
                name="uniq_profile_google_sub",
            )
        ]


class OperatorSwitch(models.Model):
    """What the operator turned on or off on their page (084); it works from the next request."""

    SIGN_UP_CLOSED = "sign_up_closed"

    name = models.CharField(max_length=30, unique=True)
    on = models.BooleanField(default=False)
    changed_at = models.DateTimeField(auto_now=True)


class PaymentDetails(models.Model):
    """How somebody can be paid (083, ADR 038). A table of its own, so that no answer about a
    profile carries it by accident. Written by `services/payment_details.py` only."""

    profile = models.OneToOneField(
        Profile, on_delete=models.CASCADE, related_name="payment_details"
    )
    revolut = models.CharField(max_length=40, blank=True, default="")
    wise = models.CharField(max_length=40, blank=True, default="")
    paypal = models.CharField(max_length=40, blank=True, default="")
    iban = models.CharField(max_length=34, blank=True, default="")
    iban_holder = models.CharField(max_length=70, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class EmailRequestKind(models.TextChoices):
    RESET = "reset"
    VERIFY = "verify"
    CHANGE = "change"
    LOGIN = "login"  # a wrong password (067)
    SIGNUP = "signup"  # 075


class EmailRequest(models.Model):
    """One accepted request to mail an inbox, or one wrong password, kept one hour for the limits.
    In Postgres, not the cache: the cache is per gunicorn worker and lost on deploy."""

    kind = models.CharField(max_length=10, choices=EmailRequestKind.choices)
    # HMAC of the normalized email: no plain addresses of people without an account.
    email_hash = models.CharField(max_length=64)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["kind", "email_hash", "created_at"], name="emailreq_kind_email"),
            models.Index(fields=["kind", "ip", "created_at"], name="emailreq_kind_ip"),
        ]


class PushSubscription(models.Model):
    """One browser/device that accepted Web Push (ticket 033).

    Hard-deleted on purpose: a device token is not ledger data, and the push service tells us
    when it is gone (404/410). `endpoint` is unique, so one browser is one row and moves to
    whoever registered it last.
    """

    profile = models.ForeignKey(
        Profile, on_delete=models.CASCADE, related_name="push_subscriptions"
    )
    endpoint = models.TextField(unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)


class NotificationSent(models.Model):
    """The only idempotence guard for scheduled pushes: one row per (profile, key), claimed
    before sending. Keys: `weekly:<ISO year>-W<ww>`, `budget:<id>:<YYYY-MM or YYYY>:warning|over`,
    `price:<answer id>:<old>:<new>:<YYYY-MM>` (066). `remind:<group>` (083) is taken again after
    72 hours, so its `created_at` is the last reminder."""

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=100)
    created_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "key"], name="uniq_notificationsent")
        ]
