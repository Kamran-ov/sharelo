import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"

PROD_ENV = {
    "DEBUG": "0",
    "HTTPS": "1",
    "SECRET_KEY": "k9Xv2mQpL7sR4tYw8ZcB6nHfJd3GaUe5VoIxT1yKrMlPq0WzSbNhCjDgEiAu",
    "ALLOWED_HOSTS": "example.test",
    "DATABASE_URL": "postgres://sharelo:sharelo@localhost:5432/sharelo",
    "RECEIPTS_DIR": "/nowhere/receipts",
}


def run_python(code: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    # E2E and every inherited flag are dropped: the E2E block neutralises security settings.
    clean = {k: v for k, v in os.environ.items() if k not in {"E2E", "HTTPS", "DEBUG"}}
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**clean, "DJANGO_SETTINGS_MODULE": "sharelo.settings", **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


CHECK = (
    "import django;django.setup();"
    "from django.core.management import call_command;"
    "call_command('check', deploy=True, fail_level='WARNING')"
)


def test_check_deploy_has_no_warnings_with_prod_env():
    result = run_python(CHECK, PROD_ENV)
    assert result.returncode == 0, result.stderr
    assert "WARNINGS" not in result.stderr and "identified" not in result.stderr


def test_check_deploy_reports_warnings_without_https():
    result = run_python(CHECK, {**PROD_ENV, "HTTPS": ""})
    assert result.returncode != 0
    for check_id in ("security.W004", "security.W008", "security.W012", "security.W016"):
        assert check_id in result.stderr


@pytest.mark.parametrize(("https", "expected"), [("1", "True True"), ("", "False False")])
def test_cookie_secure_follows_https_flag(https, expected):
    code = (
        "from django.conf import settings;"
        "print(settings.SESSION_COOKIE_SECURE, settings.CSRF_COOKIE_SECURE)"
    )
    result = run_python(code, {**PROD_ENV, "HTTPS": https})
    assert result.stdout.strip() == expected, result.stderr


def test_production_refuses_to_boot_without_a_receipts_folder():
    """070: the files would land inside the container and be gone at the next deploy."""
    code = "from django.conf import settings;print(settings.RECEIPTS_DIR)"
    refused = run_python(code, {**PROD_ENV, "RECEIPTS_DIR": ""})
    assert refused.returncode != 0 and "RECEIPTS_DIR is missing or empty" in refused.stderr
    assert run_python(code, PROD_ENV).stdout.strip() == "/nowhere/receipts"
    # Not production (the image build, a laptop): a folder beside the code.
    build = run_python(code, {**PROD_ENV, "DEBUG": "", "RECEIPTS_DIR": ""})
    assert build.stdout.strip().endswith("/backend/.receipts")


def test_no_silenced_checks():
    result = run_python(
        "from django.conf import settings;print(settings.SILENCED_SYSTEM_CHECKS)", PROD_ENV
    )
    assert result.stdout.strip() == "[]"


def test_crontab_runs_run_daily_0600_notifications_0800_and_backup_0330():
    lines = [
        line
        for line in (ROOT / "deploy" / "crontab").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    daily = [line for line in lines if "run_daily" in line]
    backups = [line for line in lines if "/backup.sh" in line]
    assert len(daily) == 1 and re.fullmatch(r"0 6 \* \* \* .*manage\.py run_daily", daily[0])
    assert backups == ["30 3 * * * /app/deploy/backup.sh"]
    # 033: the weekly summary's Monday 08:00 Rome, budget alerts the same hour every day.
    notify = [line for line in lines if "send_notifications" in line]
    assert notify == ["0 8 * * * python manage.py send_notifications"]
    # 068: test_crontab_runs_check_and_watch (test_backup_watch.py) pins the other two.
    # 085: demos end after 24 hours, so not once a day.
    assert "*/10 * * * * python manage.py demos" in lines
    assert len(lines) == 6


def test_compose_prod_declares_expected_services():
    compose = yaml.safe_load((ROOT / "compose.prod.yml").read_text())
    assert {"db", "backend", "cron"} <= set(compose["services"])
    assert compose["services"]["backend"]["environment"]["DEBUG"] in ("0", 0)


def test_cron_runs_only_in_compose():
    for path in [ROOT / "Makefile", *(ROOT / "scripts").iterdir()]:
        assert "supercronic" not in path.read_text(), path


def test_prod_settings_do_not_use_md5_hasher():
    # run_python pins DJANGO_SETTINGS_MODULE=sharelo.settings; pytest-django exports
    # sharelo.settings_test into os.environ, so the module is asserted too.
    result = run_python(
        "from django.conf import settings;"
        "print(settings.SETTINGS_MODULE);"
        "print([h for h in settings.PASSWORD_HASHERS if 'MD5' in h])",
        PROD_ENV,
    )
    assert result.stdout.split("\n")[:2] == ["sharelo.settings", "[]"], result.stderr


def test_pytest_settings_use_md5_hasher(settings):
    assert settings.SETTINGS_MODULE == "sharelo.settings_test"
    assert settings.PASSWORD_HASHERS[0].endswith("MD5PasswordHasher")


def test_compose_backend_mounts_repo_root_and_frontend_only_frontend():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    assert ".:/repo" in services["backend"]["volumes"]
    assert services["backend"]["working_dir"] == "/repo/backend"
    assert "./frontend:/app" in services["frontend"]["volumes"]
    assert not any(v.startswith(".:") for v in services["frontend"]["volumes"])


def test_frontend_test_script_never_watches():
    # Re-aimed in 034 (TZ prefix for the threads pool, two more test scripts); the property is
    # unchanged: no npm test script can enter vitest's watch mode and hang a session.
    scripts = json.loads((ROOT / "frontend" / "package.json").read_text())["scripts"]
    assert scripts["test"] == "TZ=Europe/Rome vitest run"
    for name in ("test", "test:changed", "test:coverage"):
        assert " vitest run" in f" {scripts[name]}", name
        assert "--watch" not in scripts[name] and "vitest watch" not in scripts[name], name


REQUEST = (
    "import django;django.setup();"
    "from django.test import Client;"
    "r = Client().get('/api/me', HTTP_HOST='example.test'{extra});"
    "print(r.status_code, r.get('Location'))"
)


def test_forwarded_https_request_is_not_redirected():
    # What cloudflared sends; Django's test client stands in for gunicorn here.
    result = run_python(REQUEST.format(extra=", HTTP_X_FORWARDED_PROTO='https'"), PROD_ENV)
    assert result.stdout.strip() == "200 None", result.stderr


def test_plain_http_request_is_redirected_under_https():
    result = run_python(REQUEST.format(extra=""), PROD_ENV)
    assert result.stdout.strip() == "301 https://example.test/api/me", result.stderr


TZ_CODE = "from django.conf import settings; print(settings.TIME_ZONE)"


def test_time_zone_comes_from_env():
    result = run_python(TZ_CODE, {**PROD_ENV, "TIME_ZONE": "Europe/Rome"})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Europe/Rome"


def test_time_zone_defaults_to_utc():
    result = run_python(TZ_CODE, {**PROD_ENV, "TIME_ZONE": ""})
    assert result.stdout.strip() == "UTC", result.stderr


def test_unknown_time_zone_refuses_to_boot():
    result = run_python(TZ_CODE, {**PROD_ENV, "TIME_ZONE": "Europe/Atlantis"})
    assert result.returncode != 0
    assert "TIME_ZONE" in result.stderr
