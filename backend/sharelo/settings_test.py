# pytest only (backend/pyproject.toml). Never referenced by manage.py, wsgi, compose or E2E.
import os

# 037: every external service is off in tests whatever the shell (or a compose env_file)
# exports. Removed BEFORE the import: settings.py derives EMAIL_BACKEND, PUSH_ENABLED and its
# boot refusals from these at import time, so overriding the names afterwards would leave a
# Brevo backend switched on. Removed, not set to "": a subprocess a test starts inherits the
# environment, and `docker compose config` lets an empty shell variable override the .env file
# the test wrote. Tests that need a value set it explicitly (override_settings, subprocess env).
EXTERNAL_SERVICE_ENV = (
    "BREVO_API_KEY",
    "EMAIL_FROM",
    "VAPID_PUBLIC_KEY",
    "VAPID_PRIVATE_KEY",
    "VAPID_SUBJECT",
    "HC_DAILY_URL",
    "HC_BACKUP_URL",
    "HC_DEPLOY_URL",
    "GOOGLE_CLIENT_ID",
    "ANTHROPIC_API_KEY",
)
for _name in EXTERNAL_SERVICE_ENV:
    os.environ.pop(_name, None)

from .settings import *  # noqa: E402, F403
from .settings import DATABASES  # noqa: E402

# 037: dburl builds the dict at import; a held connection per test thread exhausted Postgres
# in tabloto and surfaced as unrelated 500s.
DATABASES["default"]["CONN_MAX_AGE"] = 0

# PBKDF2 dominates the suite's runtime; the hasher is not what any test is about.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Mails are sent inline, so a test finds them in the outbox; the thread has its own tests (067).
WORK_AFTER_ANSWER = False

# The suite registers through the API everywhere; tests about the switch set it explicitly.
REGISTRATION_OPEN = True
