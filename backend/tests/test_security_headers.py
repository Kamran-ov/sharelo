"""067: headers of every kind of answer, the docs page, the body limit, and what a log holds."""

import http.client
import json
import logging
import os
import re
import socket
import subprocess
import sys
import time

import pytest
from django.http import HttpResponse
from django.test import Client, RequestFactory

from sharelo.headers import CONTENT_SECURITY_POLICY, MAX_BODY_BYTES, BodyLimitMiddleware
from sharelo.logs import RedactingFormatter, redact
from tests.test_prod_settings import BACKEND, PROD_ENV, run_python

POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://accounts.google.com/gsi/client; "
    "frame-src https://accounts.google.com/gsi/; "
    "connect-src 'self' https://accounts.google.com/gsi/; "
    "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style; "
    "img-src 'self' data: blob:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@pytest.fixture
def dist(tmp_path, settings):
    (tmp_path / "index.html").write_text("<html>shell</html>")
    (tmp_path / "sw.js").write_text("// worker")
    settings.FRONTEND_DIST = tmp_path
    settings.WHITENOISE_ROOT = tmp_path
    return tmp_path


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/", "/sw.js", "/g/1/expenses", "/api/me", "/admin/login/"])
def test_every_kind_of_answer_carries_the_policy(dist, path):
    r = Client().get(path)
    assert r.status_code == 200
    assert r["Content-Security-Policy"] == POLICY == CONTENT_SECURITY_POLICY


@pytest.mark.django_db
def test_api_answers_are_never_stored_and_other_caching_is_untouched(dist):
    c = Client()
    assert c.get("/api/me")["Cache-Control"] == "no-store"
    assert c.get("/api/no-such-route")["Cache-Control"] == "no-store"
    assert c.get("/")["Cache-Control"] == "no-cache"
    assert "max-age" in c.get("/sw.js")["Cache-Control"]


@pytest.mark.django_db
def test_docs_page_exists_only_in_development(client, settings):
    r = client.get("/api/docs/")
    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    settings.DEBUG = True
    r = client.get("/api/docs/")
    assert r.status_code == 200
    # Its scripts come from a CDN, which the policy would stop.
    assert "Content-Security-Policy" not in r


# ---- body limit ----


def test_a_body_over_the_limit_is_413_before_anything_reads_it():
    def view(request):
        raise AssertionError("the request went on")

    request = RequestFactory().post("/api/groups/", data=b"", content_type="text/plain")
    request.META["CONTENT_LENGTH"] = str(MAX_BODY_BYTES + 1)
    r = BodyLimitMiddleware(view)(request)
    assert (r.status_code, json.loads(r.content)["code"]) == (413, "file_too_large")


@pytest.mark.parametrize("length", [str(MAX_BODY_BYTES), str(2 * 1024 * 1024), "0", "", "x"])
def test_a_body_up_to_the_limit_goes_on(length):
    request = RequestFactory().post("/api/groups/", data=b"", content_type="text/plain")
    request.META["CONTENT_LENGTH"] = length
    assert BodyLimitMiddleware(lambda r: HttpResponse("ok"))(request).status_code == 200


def server_flags(workers: int) -> list[str]:
    """How the real server is started, from compose.prod.yml itself, with fewer workers."""
    text = (BACKEND.parent / "compose.prod.yml").read_text()
    flags = re.search(r"gunicorn sharelo\.wsgi --bind \S+ (--workers \d+ [^\n\"]*)", text)
    assert flags is not None
    return re.sub(r"--workers \d+", f"--workers {workers}", flags[1]).split()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def gunicorn_port():
    """The real server: only it decides what Django sees of a chunked body. No route used here
    reaches the database."""
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if k != "E2E"}
    env |= {**PROD_ENV, "HTTPS": "0", "ALLOWED_HOSTS": "localhost"}
    env["DJANGO_SETTINGS_MODULE"] = "sharelo.settings"
    server = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "gunicorn", "sharelo.wsgi", "--bind", f"127.0.0.1:{port}"]
        + server_flags(workers=1),
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            except OSError:
                time.sleep(0.1)
        yield port
    finally:
        server.terminate()
        server.wait(15)


def _post(port: int, body: bytes, chunked: bool) -> tuple[int, bytes]:
    """One write of the whole request: the server answers a chunked body without reading it, so a
    client that writes piece by piece may find the connection closed."""
    token = "a" * 32
    size = b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body) if chunked else body
    length = "Transfer-Encoding: chunked" if chunked else f"Content-Length: {len(body)}"
    head = (
        "POST /api/auth/login HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n"
        f"Cookie: csrftoken={token}\r\nX-CSRFToken: {token}\r\n"
        f"Content-Type: application/json\r\n{length}\r\n\r\n"
    )
    with socket.create_connection(("127.0.0.1", port), 30) as s:
        try:
            s.sendall(head.encode() + size)
        except (BrokenPipeError, ConnectionResetError):
            return 0, b""  # closed before it took the body: not read either
        r = http.client.HTTPResponse(s)
        try:
            r.begin()
            return r.status, r.read()
        except ConnectionResetError:
            return 0, b""


def test_through_gunicorn_a_chunked_body_reaches_no_view(gunicorn_port):
    """So a body without a length cannot pass the limit. If a server or Django update starts
    reading chunked bodies, this fails and the middleware must count bytes."""
    only_email = json.dumps({"email": "ann@example.com"}).encode()
    status, answer = _post(gunicorn_port, only_email, chunked=False)
    assert status == 400 and b"password" in answer and b"email" not in answer
    status, answer = _post(gunicorn_port, only_email, chunked=True)
    assert status == 400 and b"password" in answer and b"email" in answer
    big = json.dumps({"email": "x" * (MAX_BODY_BYTES + 1000)}).encode()
    status, answer = _post(gunicorn_port, big, chunked=True)
    assert status == 0 or (status == 400 and b"email" in answer)


def test_slow_uploads_do_not_keep_the_app_from_answering(gunicorn_port):
    """070: three phones send half a body and wait. With one request per worker the fourth person
    would wait for all of them."""
    token = "a" * 32
    head = (
        "POST /api/auth/login HTTP/1.1\r\nHost: localhost\r\n"
        f"Cookie: csrftoken={token}\r\nX-CSRFToken: {token}\r\n"
        'Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{"email": '
    )
    slow = [socket.create_connection(("127.0.0.1", gunicorn_port), 5) for _ in range(3)]
    try:
        for s in slow:
            s.sendall(head.encode())
        time.sleep(0.5)  # until each of them holds its place
        c = http.client.HTTPConnection("127.0.0.1", gunicorn_port, timeout=5)
        c.request("GET", "/api/health", headers={"Host": "localhost"})
        assert c.getresponse().status == 200
        for s in slow:  # and they really were still being read
            s.sendall(b" " * 89 + b"}")
            assert http.client.HTTPResponse(s).fp.readline().startswith(b"HTTP/1.1 400")
    finally:
        for s in slow:
            s.close()


# ---- logs ----


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Internal Server Error: /api/join/AbC-12_x/claim", "/join/[hidden]"),
        ("GET /reset/MQ/dk48ph-971ecee4", "/reset/[hidden]"),
        ("https://x.test/verify/eyJwIjo:1abc:sig.", "/verify/[hidden]"),
        ("/confirm-email/eyJwIjo:1abc", "/confirm-email/[hidden]"),
        ("/sign-up/eyJlIjo:1abc:sig", "/sign-up/[hidden]"),
        ("Key (username)=(ann.b+c@example.co.uk) already exists", "(username)=([hidden])"),
        ("Cookie: sessionid=abc123; csrftoken=def456", "sessionid=[hidden]; csrftoken=[hidden]"),
        ("{'X-Splitwise-Key': 'k-secret'}", "'X-Splitwise-Key': '[hidden]"),
        ("Authorization: Bearer k-secret", "Authorization: [hidden]"),
    ],
)
def test_redact_hides_the_secret_and_keeps_the_rest(text, kept):
    out = redact(text)
    assert kept in out
    for secret in ("AbC-12_x", "971ecee4", "eyJwIjo", "ann.b", "abc123", "def456", "k-secret"):
        assert secret not in out


@pytest.mark.parametrize(
    "text",
    [
        "conflict IntegrityError sqlstate=23505 constraint=uniq_member_group_profile",
        "recurring rule 12 failed",
        "/api/groups/12/expenses/",
        "push to fcm.googleapis.com failed: HTTP 500",
    ],
)
def test_redact_leaves_an_ordinary_line_alone(text):
    assert redact(text) == text


def test_redact_hides_the_configured_keys(settings):
    settings.BREVO_API_KEY = "xkeysib-123"
    settings.VAPID_PRIVATE_KEY = "vapid-456"
    settings.SECRET_KEY = "secret-789"  # noqa: S105
    assert redact("xkeysib-123 vapid-456 secret-789") == "[hidden] [hidden] [hidden]"


def test_formatter_covers_the_traceback():
    try:
        raise ValueError("duplicate ann@example.com at /reset/MQ/tok-1")
    except ValueError:
        record = logging.LogRecord("x", 40, "f", 1, "boom %s", ("b@c.de",), sys.exc_info())
    out = RedactingFormatter().format(record)
    assert "Traceback" in out and "ValueError: duplicate [hidden] at /reset/[hidden]" in out
    assert "b@c.de" not in out


ERROR_500 = """
import django; django.setup()
from django.test import Client
from accounts.api import views
def boom(request):
    raise ValueError("duplicate ann@example.com at /reset/MQ/tok-1")
views.me_body = boom
r = Client(raise_request_exception=False).get("/api/me", secure=True, HTTP_HOST="example.test")
print("status", r.status_code)
"""


def test_a_500_in_production_is_logged_once_with_its_traceback_and_no_address():
    r = run_python(ERROR_500, PROD_ENV)
    assert r.stdout.split() == ["status", "500"], r.stderr
    assert r.stderr.count("Internal Server Error: /api/me") == 1
    assert r.stderr.count("Traceback (most recent call last)") == 1
    assert "ValueError: duplicate [hidden]" in r.stderr
    assert "ann@example.com" not in r.stderr and "tok-1" not in r.stderr


SEND = """
import django; django.setup()
from django.core.mail import send_mail
send_mail("Reset", "open https://x.test/reset/MQ/tok-1", None, ["ann@example.com"])
"""


def test_without_a_brevo_key_a_server_says_only_that_a_mail_was_not_sent():
    r = run_python(SEND, {**PROD_ENV, "BREVO_API_KEY": ""})
    out = r.stdout + r.stderr
    assert "email not sent" in out
    assert "ann@example.com" not in out and "tok-1" not in out
    laptop = run_python(SEND, {**PROD_ENV, "HTTPS": "0", "BREVO_API_KEY": ""})
    assert "ann@example.com" in laptop.stdout and "tok-1" in laptop.stdout
