import io
import json
import os
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.email import brevo
from accounts.services import emails

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
BREVO_BACKEND = "accounts.email.backend.BrevoEmailBackend"


class FakeResponse:
    def __init__(self, status=201, body=b'{"messageId": "<m-1@smtp-relay.brevo.com>"}'):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def brevo_on(settings):
    settings.BREVO_API_KEY = "xkeysib-test"
    settings.EMAIL_BACKEND = BREVO_BACKEND
    settings.DEFAULT_FROM_EMAIL = "Sharelo <no-reply@sharelo.example>"


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_urlopen(request, timeout):
        seen.append(
            {
                "url": request.full_url,
                "headers": {k.lower(): v for k, v in request.header_items()},
                "body": json.loads(request.data),
                "timeout": timeout,
            }
        )
        return FakeResponse()

    monkeypatch.setattr(brevo.urllib.request, "urlopen", fake_urlopen)
    return seen


@pytest.mark.django_db
def test_brevo_backend_sends_recipient_subject_and_link(brevo_on, calls):
    from rest_framework.test import APIClient

    from accounts.services.auth import register

    register("ann@example.com", "correct-horse-battery-staple", "Ann")
    calls.clear()
    assert (
        APIClient().post("/api/auth/password-reset", {"email": "ann@example.com"}, format="json")
    ).status_code == 200
    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == "xkeysib-test"
    assert call["timeout"] == 10
    body = call["body"]
    assert body["sender"] == {"name": "Sharelo", "email": "no-reply@sharelo.example"}
    assert body["to"] == [{"email": "ann@example.com"}]
    assert body["subject"] == "Reset your Sharelo password"
    assert "http://testserver/reset/" in body["textContent"]
    assert "http://testserver/reset/" in body["htmlContent"]


def test_brevo_error_raises_with_status_and_body(monkeypatch, brevo_on):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"code":"unauthorized"}')
        )

    monkeypatch.setattr(brevo.urllib.request, "urlopen", refuse)
    message = emails.test_message("ann@example.com", "https://sharelo.example")
    with pytest.raises(brevo.BrevoError) as info:
        message.send()
    assert (info.value.status, info.value.body) == (401, '{"code":"unauthorized"}')
    again = emails.test_message("ann@example.com", "https://sharelo.example")
    assert again.send(fail_silently=True) == 0


def test_brevo_network_error_and_bad_reply_raise(monkeypatch):
    monkeypatch.setattr(
        brevo.urllib.request,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(urllib.error.URLError("dns")),
    )
    kwargs = dict(api_key="k", sender=("", "a@b.c"), to="x@y.z", subject="s", text="t", html="h")
    with pytest.raises(brevo.BrevoError):
        brevo.send(**kwargs)
    monkeypatch.setattr(
        brevo.urllib.request, "urlopen", lambda request, timeout: FakeResponse(body=b"not json")
    )
    with pytest.raises(brevo.BrevoError):
        brevo.send(**kwargs)
    monkeypatch.setattr(brevo.urllib.request, "urlopen", lambda request, timeout: FakeResponse())
    assert brevo.send(**kwargs) == "<m-1@smtp-relay.brevo.com>"


def run_python(code: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    clean = {
        k: v
        for k, v in os.environ.items()
        if k not in {"E2E", "HTTPS", "DEBUG", "BREVO_API_KEY", "EMAIL_FROM", "E2E_MAIL_DIR"}
    }
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env={**clean, "DJANGO_SETTINGS_MODULE": "sharelo.settings", "SECRET_KEY": "t", **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


SEND = (
    "import django;django.setup();"
    "from django.core.management import call_command;"
    "call_command('send_test_email','ann@example.com')"
)


def test_without_brevo_key_email_goes_to_console_log():
    r = run_python(SEND, {"BREVO_API_KEY": ""})
    assert r.returncode == 0, r.stderr
    assert "Subject: Sharelo test email" in r.stdout
    assert "http://localhost:8000/login" in r.stdout
    assert "sent via console" in r.stdout


def test_brevo_key_without_email_from_refuses_to_boot():
    for email_from in ("", "no address"):
        r = run_python("import sharelo.settings", {"BREVO_API_KEY": "k", "EMAIL_FROM": email_from})
        assert r.returncode != 0
        assert "EMAIL_FROM is missing" in r.stderr


def test_brevo_key_with_email_from_boots_with_brevo_backend():
    code = (
        "import sharelo.settings as s;print(s.EMAIL_BACKEND, s.EMAIL_ENABLED, s.DEFAULT_FROM_EMAIL)"
    )
    r = run_python(code, {"BREVO_API_KEY": "k", "EMAIL_FROM": "Sharelo <no-reply@x.example>"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == [BREVO_BACKEND, "True", "Sharelo", "<no-reply@x.example>"]


def test_e2e_mode_writes_mail_files_and_requires_e2e_mail_dir(tmp_path):
    e2e = {
        "E2E": "1",
        "DATABASE_URL": "postgres://sharelo:sharelo@localhost:5432/sharelo_e2e",
        "ALLOWED_HOSTS": "localhost",
    }
    r = run_python("import sharelo.settings", e2e)
    assert r.returncode != 0
    assert "E2E_MAIL_DIR is missing" in r.stderr
    r = run_python(SEND, e2e | {"E2E_MAIL_DIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert "sent via filebased" in r.stdout
    (written,) = list(tmp_path.iterdir())
    assert "To: ann@example.com" in written.read_text()


def test_email_counts_as_on_where_mails_arrive(tmp_path):
    """075: a key, or E2E's mail files. A server without a key says off, so sign-up stays as it was."""
    code = "import sharelo.settings as s;print(s.EMAIL_ENABLED)"
    e2e = {
        "E2E": "1",
        "DATABASE_URL": "postgres://sharelo:sharelo@localhost:5432/sharelo_e2e",
        "ALLOWED_HOSTS": "localhost",
        "E2E_MAIL_DIR": str(tmp_path),
    }
    assert run_python(code, e2e).stdout.strip() == "True"
    assert run_python(code, {"BREVO_API_KEY": ""}).stdout.strip() == "False"


def test_e2e_mode_never_overrides_a_configured_brevo_key(tmp_path):
    code = "import sharelo.settings as s;print(s.EMAIL_BACKEND)"
    r = run_python(
        code,
        {
            "E2E": "1",
            "DATABASE_URL": "postgres://sharelo:sharelo@localhost:5432/sharelo_e2e",
            "BREVO_API_KEY": "k",
            "EMAIL_FROM": "a@b.example",
        },
    )
    assert r.stdout.strip() == BREVO_BACKEND, r.stderr


WARNING = "BREVO_API_KEY is empty"
PROD = {"HTTPS": "1", "ALLOWED_HOSTS": "sharelo.example"}


def test_https_without_brevo_key_logs_one_warning():
    r = run_python("import django;django.setup()", PROD | {"BREVO_API_KEY": ""})
    assert r.returncode == 0, r.stderr
    assert r.stderr.count(WARNING) == 1


def test_brevo_key_set_logs_no_warning():
    env = PROD | {"BREVO_API_KEY": "k", "EMAIL_FROM": "a@b.example"}
    r = run_python("import django;django.setup()", env)
    assert r.returncode == 0, r.stderr
    assert WARNING not in r.stderr
    # Laptop (no HTTPS) without a key: console backend, no warning either.
    r = run_python("import django;django.setup()", {"BREVO_API_KEY": ""})
    assert WARNING not in r.stderr


def test_send_test_email_command_reports_backend_and_fails_on_brevo_error(
    brevo_on, calls, monkeypatch
):
    out = io.StringIO()
    call_command("send_test_email", "ann@example.com", stdout=out)
    assert "sent via brevo, message id <m-1@smtp-relay.brevo.com>" in out.getvalue()
    assert calls[0]["body"]["to"] == [{"email": "ann@example.com"}]

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "Bad", {}, io.BytesIO(b"bad sender"))

    monkeypatch.setattr(brevo.urllib.request, "urlopen", refuse)
    with pytest.raises(CommandError, match="status 400.*bad sender"):
        call_command("send_test_email", "ann@example.com", stdout=io.StringIO())


def test_send_test_email_logo_uses_server_host(settings):
    settings.HTTPS = True
    settings.ALLOWED_HOSTS = ["sharelo.example"]
    call_command("send_test_email", "ann@example.com", stdout=io.StringIO())
    html = mail.outbox[0].alternatives[0][0]
    assert '<img src="https://sharelo.example/icons/icon-192.png"' in html
    assert "https://sharelo.example/login" in mail.outbox[0].body


def test_send_test_email_origin_flag_wins_and_bad_origin_fails(settings):
    settings.HTTPS = True
    settings.ALLOWED_HOSTS = ["sharelo.example"]
    call_command(
        "send_test_email", "a@b.example", origin="https://other.example", stdout=io.StringIO()
    )
    assert (
        '<img src="https://other.example/icons/icon-192.png"' in mail.outbox[0].alternatives[0][0]
    )
    for bad in ("other.example", "https://other.example/path", "ftp://x.example", "https://"):
        with pytest.raises(CommandError, match="scheme://host"):
            call_command("send_test_email", "a@b.example", origin=bad, stdout=io.StringIO())
    assert len(mail.outbox) == 1


def test_brevo_is_called_only_from_the_client_module():
    hits = [
        p.relative_to(BACKEND).as_posix()
        for p in BACKEND.rglob("*.py")
        if "tests" not in p.parts and "api.brevo.com" in p.read_text()
    ]
    assert hits == ["accounts/email/brevo.py"]
