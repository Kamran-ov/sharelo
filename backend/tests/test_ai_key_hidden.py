"""095 KEY 4: the key is in the request to Claude and nowhere else."""

import io
import logging

import pytest
from anthropic._utils import _logs
from django.apps import apps
from django.db import connection

from pantry.services.receipt_reading import INSTRUCTION
from sharelo.logs import RedactingFormatter
from tests import ai_kit
from tests.ai_kit import KEY, ready, refusal, send_photo

pytestmark = pytest.mark.django_db


def _boom(request):
    raise RuntimeError(f"bug while holding {KEY}")


def _timeout(request):
    import httpx2

    raise httpx2.ReadTimeout(f"timed out with {KEY}", request=request)


TROUBLE = {
    "wrong key": lambda: refusal(401, "authentication_error", f"invalid x-api-key {KEY}"),
    "bad request that repeats it": lambda: refusal(400, "invalid_request_error", f"got {KEY}"),
    "server error": lambda: refusal(500, "api_error", f"trace {KEY}"),
    "time-out": lambda: _timeout,
    "a bug": lambda: _boom,
}


@pytest.fixture
def logged(monkeypatch):
    """Everything any logger writes at any level, raw and as the server's log would show it."""
    raw, shown = io.StringIO(), io.StringIO()
    plain, redacting = logging.StreamHandler(raw), logging.StreamHandler(shown)
    redacting.setFormatter(RedactingFormatter())
    monkeypatch.setenv("ANTHROPIC_LOG", "debug")
    # What the package does while it is loaded, and that is after our settings.
    _logs.setup_logging()
    theirs = [logging.getLogger("anthropic"), logging.getLogger("httpx2")]
    assert {x.level for x in theirs} == {logging.DEBUG}
    root = logging.getLogger()
    level = root.level
    root.setLevel(logging.DEBUG)
    for handler in (plain, redacting):
        handler.setLevel(logging.DEBUG)
        root.addHandler(handler)
    yield raw, shown
    for logger in theirs:
        logger.setLevel(logging.WARNING)
    root.setLevel(level)
    for handler in (plain, redacting):
        root.removeHandler(handler)


def whole_database() -> str:
    found = []
    with connection.cursor() as cursor:
        for model in apps.get_models():
            cursor.execute(f'SELECT t::text FROM "{model._meta.db_table}" t')
            found += [row[0] for row in cursor.fetchall()]
    return "\n".join(found)


@pytest.mark.parametrize("what", TROUBLE)
def test_the_key_is_in_no_answer_log_or_row(world, claude, logged, what):
    ready(world.a)
    client = world.login(world.a)
    client.raise_request_exception = False
    claude.answers(TROUBLE[what]())
    answer = send_photo(client, world.home)
    assert answer.status_code >= 500
    # It was there, or this test would show nothing.
    sent = claude.requests[0].headers
    assert KEY in (sent.get("x-api-key", "") + sent.get("authorization", ""))
    raw, shown = logged
    assert KEY not in answer.content.decode()
    assert KEY not in shown.getvalue()
    assert KEY not in whole_database()
    assert KEY not in raw.getvalue()


def test_the_key_is_hidden_wherever_it_is_written(settings):
    from sharelo.logs import redact

    settings.ANTHROPIC_API_KEY = "not-in-the-usual-form"
    assert "not-in-the-usual-form" not in redact("key not-in-the-usual-form")
    # Also one that is not ours any more.
    assert ai_kit.KEY not in redact(f"old {ai_kit.KEY}.")


def test_a_debug_switch_of_the_machine_writes_no_request(world, claude, logged):
    """Or the photo and the product names would be in the log."""
    ready(world.a)
    assert send_photo(world.login(world.a), world.home).status_code == 200
    raw, _ = logged
    assert len(claude.requests) == 1
    for private in ("Request options", "image/jpeg", INSTRUCTION[:40], "api.anthropic.com"):
        assert private not in raw.getvalue()
