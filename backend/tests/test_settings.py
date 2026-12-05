import os
import subprocess
import sys
from pathlib import Path

import pytest

from sharelo.dburl import parse_database_url

BACKEND = Path(__file__).resolve().parents[1]


def test_database_url_is_parsed():
    cfg = parse_database_url("postgres://me:p%40ss@example.test:5433/mydb")
    assert (cfg["NAME"], cfg["USER"], cfg["PASSWORD"], cfg["HOST"], cfg["PORT"]) == (
        "mydb",
        "me",
        "p@ss",
        "example.test",
        "5433",
    )
    assert cfg["ENGINE"] == "django.db.backends.postgresql"


def test_database_url_rejects_non_postgres_scheme():
    with pytest.raises(ValueError):
        parse_database_url("sqlite:///x")


# ---- 037: test settings switch every external service off ----

EXTERNAL_ON = {
    "BREVO_API_KEY": "k",
    "EMAIL_FROM": "Sharelo <no-reply@x.example>",
    "VAPID_SUBJECT": "mailto:a@b.c",
    "HC_DAILY_URL": "https://hc.example/x",
    "GOOGLE_CLIENT_ID": "abc.apps.example",
}
REPORT = (
    "import django;django.setup();from django.conf import settings as s;"
    "print(s.EMAIL_ENABLED, s.PUSH_ENABLED, repr(s.HC_DAILY_URL), repr(s.GOOGLE_CLIENT_ID),"
    " s.EMAIL_BACKEND)"
)


def _boot(settings_module: str) -> list[str]:
    from accounts.push.keys import generate

    public, private = generate()
    env = {k: v for k, v in os.environ.items() if k not in {"E2E", "HTTPS", "DEBUG"}}
    env.update(EXTERNAL_ON, VAPID_PUBLIC_KEY=public, VAPID_PRIVATE_KEY=private)
    env.update(DJANGO_SETTINGS_MODULE=settings_module, SECRET_KEY="t")
    done = subprocess.run(
        [sys.executable, "-c", REPORT],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


def test_test_settings_switch_every_external_service_off_whatever_the_environment():
    email, push, hc, google, backend = _boot("sharelo.settings_test")
    assert (email, push, hc, google) == ("False", "False", "''", "''")
    assert "brevo" not in backend.lower()


def test_production_settings_still_read_those_variables():
    email, push, hc, google, backend = _boot("sharelo.settings")
    assert (email, push, hc, google) == (
        "True",
        "True",
        "'https://hc.example/x'",
        "'abc.apps.example'",
    )
    assert "brevo" in backend.lower()


def test_test_database_connections_are_not_kept_open():
    from django.conf import settings

    assert settings.DATABASES["default"]["CONN_MAX_AGE"] == 0
