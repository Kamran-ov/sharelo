import os
import zoneinfo
from pathlib import Path

from .dburl import parse_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

# Compose default; the cloud session and the Makefile export a localhost URL instead.
DEFAULT_DATABASE_URL = "postgres://sharelo:sharelo@db:5432/sharelo"


def required_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is missing or empty; see .env.example")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    """A typo (`ture`) must refuse to boot, not silently read as the default."""
    value = os.environ.get(name, "").strip().lower()
    if value == "":
        return default
    if value in ("1", "true"):
        return True
    if value in ("0", "false"):
        return False
    raise RuntimeError(f"{name}={value!r} is not one of 1, true, 0, false")


def env_number(name: str, default: int) -> int:
    """A whole number above 0. Anything else refuses to boot: "no limit" is never a typo away."""
    value = os.environ.get(name, "").strip()
    if value == "":
        return default
    if not (value.isascii() and value.isdigit() and int(value) > 0):
        raise RuntimeError(f"{name}={value!r} is not a whole number above 0")
    return int(value)


SECRET_KEY = required_env("SECRET_KEY")
DEBUG = os.environ.get("DEBUG", "") == "1"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]

# Browser tests run the real server on plain http against a throwaway `*_e2e` database.
E2E = os.environ.get("E2E") == "1"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "accounts",
    "ledger",
    "importers",
    "pantry",
    "ai",
]

MIDDLEWARE = [
    # First: /api/health answers before host validation and the SSL redirect (044 class 25).
    "sharelo.health.HealthMiddleware",
    # Before everything that can answer, static files included (067).
    "sharelo.headers.HeadersMiddleware",
    "sharelo.headers.BodyLimitMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # /demo/api/ (085). Before the session, which means nothing in a demo.
    "sharelo.demo.middleware.DemoMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "sharelo.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "sharelo.wsgi.application"
ASGI_APPLICATION = "sharelo.asgi.application"

DATABASES = {"default": parse_database_url(os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))}
if os.environ.get("TEST_DATABASE_NAME"):
    DATABASES["default"]["TEST"] = {"NAME": os.environ["TEST_DATABASE_NAME"]}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
# Server: Europe/Rome (compose.prod.yml). "Today" everywhere is timezone.localdate() in this zone.
TIME_ZONE = os.environ.get("TIME_ZONE") or "UTC"
try:
    zoneinfo.ZoneInfo(TIME_ZONE)
except (zoneinfo.ZoneInfoNotFoundError, ValueError) as exc:
    raise RuntimeError(f"TIME_ZONE={TIME_ZONE!r} is not a known time zone") from exc
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# The built SPA (sw.js, manifest, icons, assets) is served from the site root by whitenoise;
# index.html itself goes through SpaIndexView so deep links work. A missing dir only warns.
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST") or BASE_DIR / "frontend_dist")
WHITENOISE_ROOT = FRONTEND_DIST

# 070: receipt files. compose.prod.yml sets DEBUG=0 and this together; without it the files would
# land inside the container and be gone at the next deploy, so production refuses to boot.
RECEIPTS_DIR = Path(
    required_env("RECEIPTS_DIR")
    if os.environ.get("DEBUG") == "0"
    else os.environ.get("RECEIPTS_DIR") or BASE_DIR / ".receipts"
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_THROTTLE_RATES": {"auth": "10/min", "link": "30/min", "demo": "10/min"},
    # 0 = ignore X-Forwarded-For, so a client cannot mint a fresh throttle bucket per request.
    "NUM_PROXIES": 0,
    "EXCEPTION_HANDLER": "accounts.api.errors.handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "sharelo",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Without this, a second `status` enum renames the existing `StatusEnum` (member claim
    # state) that the frontend already reads.
    "ENUM_NAME_OVERRIDES": {
        "StatusEnum": ["joined", "guest", "unclaimed", "ended"],
        "BankRowStatusEnum": "importers.models.BankRowStatus",
        # ShopRule.preset shares the choice set with Expense.split_type: keep one name.
        "SplitTypeEnum": "ledger.models.SplitType",
        # Two `source` fields (expense, bank row) with different choices: name both, so the
        # existing SourceEnum keeps its name.
        "SourceEnum": "ledger.models.Source",
        "BankSourceEnum": "importers.models.BankSource",
        # Three `decision` fields (resolve, resolve-chosen items, suggestion), two choice sets:
        # name both so the existing names stay (053).
        "ResolveDecisionEnum": ["shared", "personal", "skip"],
        "SuggestionDecisionEnum": ["shared", "personal"],
        # 056: Group.kind; another `kind` field (a different choice set) keeps its own name.
        "GroupKindEnum": ["home", "trip", "other"],
        # 060: a bank format's file type (model, mapping and sniff share it).
        "BankFileTypeEnum": ["csv", "xlsx"],
        # 066: rules are monthly or yearly, a found payment may also be weekly.
        "FrequencyEnum": "ledger.models.Frequency",
        "PaymentCadenceEnum": "ledger.models.PaymentCadence",
        # 093: a product's place in the shop; the groups list has a `section` of its own (056).
        "ShopSectionEnum": "pantry.models.Section",
        "ShoppingItemUnitEnum": ["g", "ml", "piece"],
        "SectionEnum": ["main", "active", "settled", "hidden"],
        # 096: what became of a change of the list (093), and an ingredient of a meal.
        "ResultEnum": ["done", "gone", "refused"],
        "IngredientResultEnum": ["home", "basic", "short", "kept", "missing"],
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{n}"}
    for n in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
CSRF_FAILURE_VIEW = "accounts.api.errors.csrf_failure"
# HTTPS=1: served over https behind a proxy or tunnel. Plain http on localhost must still sign in.
HTTPS = os.environ.get("HTTPS", "") == "1"
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SECURE = HTTPS
SESSION_COOKIE_SAMESITE = "Lax"
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if HTTPS:
    # Safe to trust only because nothing reaches gunicorn except the proxy: on the server no
    # service publishes a host port (deploy/compose.server.yml), cloudflared is the only client.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

if E2E:
    from .e2e import check_e2e_settings, parse_worker, worker_database_name

    # Playwright worker N runs its own backend on its own database (ticket 034, docs/testing.md).
    # Empty means unset, as for every env var here.
    if os.environ.get("E2E_WORKER"):
        DATABASES["default"]["NAME"] = worker_database_name(
            DATABASES["default"]["NAME"], parse_worker(os.environ["E2E_WORKER"])
        )
    check_e2e_settings(DATABASES["default"]["NAME"], os.environ.get("ALLOWED_HOSTS"))
    DEBUG = False
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    # Every `not DEBUG`-derived security setting is neutralised here: plain http, no redirects.
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
    SECURE_SSL_REDIRECT = False
    SECURE_HSTS_SECONDS = 0
    SECURE_PROXY_SSL_HEADER = None
    REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
        "auth": "100000/min",
        "link": "100000/min",
        "demo": "100000/min",
    }

# Closed unless Kamran opens it; a session that opened a share link may still register
# (accounts/services/access.py:can_register).
REGISTRATION_OPEN = env_bool("REGISTRATION_OPEN", False)

# What one account may add (084; counted in accounts/services/limits.py, docs/ops.md "Limits").
LIMIT_GROUPS = env_number("LIMIT_GROUPS", 100)
LIMIT_GROUP_MEMBERS = env_number("LIMIT_GROUP_MEMBERS", 50)
LIMIT_EXPENSES_PER_DAY = env_number("LIMIT_EXPENSES_PER_DAY", 300)
LIMIT_IMPORT_ROWS = env_number("LIMIT_IMPORT_ROWS", 10_000)
LIMIT_RECEIPT_MB = env_number("LIMIT_RECEIPT_MB", 500)
LIMIT_SHOPPING_PER_DAY = env_number("LIMIT_SHOPPING_PER_DAY", 2_000)

# The demo without an account (085, docs/ops.md "Demo"): on or off, how many at the same time, and
# how many of these for one network.
DEMO_OPEN = env_bool("DEMO_OPEN", True)
DEMO_MAX = env_number("DEMO_MAX", 50)
DEMO_PER_NETWORK = env_number("DEMO_PER_NETWORK", 10)

# What the privacy page says about this server (084). An empty one is a problem on /admin/health/.
OPERATOR_NAME = os.environ.get("OPERATOR_NAME", "").strip()
OPERATOR_CONTACT = os.environ.get("OPERATOR_CONTACT", "").strip()
# Optional (090): an empty one has no line on the page and is no problem.
OPERATOR_ADDRESS = os.environ.get("OPERATOR_ADDRESS", "").strip()
OPERATOR_REGISTER = os.environ.get("OPERATOR_REGISTER", "").strip()
HOSTING = os.environ.get("HOSTING", "").strip()
# How long backups stay: here (deploy/backup.sh reads the same variable) and at BACKUP_REMOTE, where
# a rule of the storage removes them. watch_backups reports a file that is older.
BACKUP_KEEP = env_number("BACKUP_KEEP", 14)
BACKUP_REMOTE_DAYS = env_number("BACKUP_REMOTE_DAYS", 90)
BACKUP_REMOTE_ON = bool(os.environ.get("BACKUP_REMOTE", ""))

# Trust Cloudflare's CF-Connecting-IP (sharelo/net.py:client_ip). Safe only on the server, where
# no service publishes a host port, so every request comes through cloudflared and Cloudflare
# overwrites the header at its edge (deploy/compose.server.yml forces it on).
TRUST_CF_HEADER = env_bool("TRUST_CF_HEADER", False)

# healthchecks.io ping URL for run_daily; empty = no ping (docs/ops.md "Alerts").
HC_DAILY_URL = os.environ.get("HC_DAILY_URL", "")

# Claude (095, docs/ops.md "Reading receipts with Claude"). Optional by design: no key = no button
# and no call. Under E2E the answers are recorded ones (ai/e2e_fake.py), whatever the key is.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip() or ("e2e" if E2E else "")
AI_MODEL_RECEIPTS = os.environ.get("AI_MODEL_RECEIPTS", "").strip() or "claude-haiku-5-5"
AI_MODEL_MEALS = os.environ.get("AI_MODEL_MEALS", "").strip() or "claude-sonnet-5-6"  # 096
# For the whole server and a calendar month in UTC; and for one account and a day.
AI_MONTHLY_LIMIT_USD = env_number("AI_MONTHLY_LIMIT_USD", 5)
AI_CALLS_PER_DAY = env_number("AI_CALLS_PER_DAY", 20)


def check_ai_models(key: str, models: dict[str, str]) -> None:
    """The limit works only for a model whose price is known."""
    from ai.prices import PRICES

    for name, model in models.items():
        if key and model not in PRICES:
            raise RuntimeError(f"{name}={model!r} has no price in ai/prices.py")


check_ai_models(
    ANTHROPIC_API_KEY,
    {"AI_MODEL_RECEIPTS": AI_MODEL_RECEIPTS, "AI_MODEL_MEALS": AI_MODEL_MEALS},
)

# Email (ticket 028). Optional by design: no key = no email service, messages go to the log.
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "")
if BREVO_API_KEY and "@" not in EMAIL_FROM:
    raise RuntimeError("EMAIL_FROM is missing or not an address while BREVO_API_KEY is set")
DEFAULT_FROM_EMAIL = EMAIL_FROM or "Sharelo <no-reply@localhost>"
# True under E2E too: mails do arrive there, as files (075).
EMAIL_ENABLED = bool(BREVO_API_KEY) or E2E
if BREVO_API_KEY:
    EMAIL_BACKEND = "accounts.email.backend.BrevoEmailBackend"
elif E2E:
    # Specs read the link from these files (docs/e2e.md); never outside E2E mode.
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = required_env("E2E_MAIL_DIR")
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
if HTTPS and not BREVO_API_KEY:
    import logging

    # 067: a mail holds an address and a working link, neither of which belongs in a server log.
    EMAIL_BACKEND = "accounts.email.backend.NotSentBackend"
    logging.getLogger("sharelo").warning(
        "BREVO_API_KEY is empty: password reset and verification emails are not sent"
    )

# 067: Django's default drops every 500 when DEBUG=0. One handler to stderr (docker logs), behind
# one formatter that removes addresses, tokens and keys, also from tracebacks.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"redacted": {"()": "sharelo.logs.RedactingFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "redacted"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": [], "level": "WARNING", "propagate": True},
        # 4xx answers are normal traffic, not log lines.
        "django.request": {"level": "ERROR"},
        # runserver's own line per request (development only; gunicorn never writes to it).
        "django.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # 095: at DEBUG (ANTHROPIC_LOG) they write whole requests, photo and all.
        "anthropic": {"level": "WARNING"},
        "httpx2": {"level": "WARNING"},
        "httpcore2": {"level": "WARNING"},
    },
}
# Web Push (ticket 033). Optional by design: none set = feature hidden. One set means all three
# are required, so a half-configured server refuses to boot instead of failing every push.
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "")


def check_vapid(public: str, private: str, subject: str) -> bool:
    """True when push is on; refuses a partial or malformed configuration."""
    given = [bool(public), bool(private), bool(subject)]
    if not any(given):
        return False
    if not all(given):
        raise RuntimeError(
            "VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY and VAPID_SUBJECT must all be set, or none"
        )
    if not subject.startswith(("mailto:", "https://")):
        raise RuntimeError("VAPID_SUBJECT must start with mailto: or https://")
    # A pasted pair that does not match boots fine and then every push is refused (403).
    from accounts.push.keys import public_from_private

    try:
        matches = public_from_private(private) == public
    except Exception as exc:
        raise RuntimeError("VAPID_PRIVATE_KEY is not a valid key") from exc
    if not matches:
        raise RuntimeError("VAPID_PUBLIC_KEY does not belong to VAPID_PRIVATE_KEY")
    return True


PUSH_ENABLED = check_vapid(VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT)

# 067: the reset mail is sent in a thread after the answer (sharelo/background.py).
WORK_AFTER_ANSWER = True

# Password reset links: 1 hour; single use comes from the token hashing the password.
PASSWORD_RESET_TIMEOUT = 3600

# Optional by design: empty disables Google sign-in rather than refusing to boot.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")

# Written by deploy/update.sh into .release.env; empty on a laptop or in tests ("development
# build" in Settings), so optional by design.
SHARELO_COMMIT = os.environ.get("SHARELO_COMMIT", "")
SHARELO_DEPLOYED_AT = os.environ.get("SHARELO_DEPLOYED_AT", "")
