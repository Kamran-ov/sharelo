"""The only caller of Claude (095, ADR 043). It knows nothing of receipts or meals: `ask` sends what
it is given and returns JSON, or raises a `LedgerError` that a person can read.

The key must not get out. So no exception of the SDK leaves this file, and nothing of its text is
logged: Claude repeats in an error what it was sent.

`anthropic` is loaded by `_sdk` and not above: it takes over a second, and every `manage.py`
command loads this file with the addresses of the app, also where no key is set.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from django.conf import settings

from accounts.models import Profile
from ai import spending
from ai.prices import Usage, highest
from ledger.errors import LedgerError
from sharelo.user_agent import user_agent

if TYPE_CHECKING:
    import anthropic

log = logging.getLogger(__name__)

# Written out, or ANTHROPIC_BASE_URL of the machine could send the photos somewhere else.
ADDRESS = "https://api.anthropic.com"
MAX_TOKENS = 16_000
EFFORT = "medium"

# Cloudflare gives up after 100 s: 10 + 5 + 75 stays below (`spending.RUNNING_ENDS` too).
SECONDS = 75.0
RETRY_WITHIN = 10.0
LONGEST_PAUSE = 5.0
PAUSE = 1.0

# Claude refused before its model ran, so nothing is charged. Anything else may have cost money.
FREE = {400, 401, 403, 404, 413, 429, 529}
BUSY = {429, 529}

NOT_NOW = "This does not work right now. Nothing was changed."
TOO_LONG = "It took too long. Nothing was changed."
OF_NO_USE = "Claude's answer could not be used. Nothing was changed."
TOO_MANY = "Claude has too much to do. Try again in a minute. Nothing was changed."


@dataclass(frozen=True)
class Picture:
    """A JPEG in base64."""

    data: str


def _sdk():
    """The package. With ANTHROPIC_LOG=debug it turns its own log up while it is loaded, after our
    settings (`LOGGING`), and then writes whole requests: the photo, and after a failure the key."""
    import anthropic

    for name in ("anthropic", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    return anthropic


def _http() -> anthropic.DefaultHttpxClient:
    anthropic = _sdk()
    if settings.E2E:
        from ai.e2e_fake import transport

        return anthropic.DefaultHttpxClient(transport=transport())
    return anthropic.DefaultHttpxClient()


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _blocks(content: Sequence[Picture | str]) -> list[dict[str, Any]]:
    return [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": c.data},
        }
        if isinstance(c, Picture)
        else {"type": "text", "text": c}
        for c in content
    ]


def ask(
    profile: Profile,
    purpose: str,
    model: str,
    system: str,
    content: Sequence[Picture | str],
    schema: dict[str, Any],
    *,
    max_tokens: int = MAX_TOKENS,
    effort: str = EFFORT,
    if_unusable: str = OF_NO_USE,
) -> dict[str, Any]:
    """Claude's answer as JSON of the form `schema`. Its values are not checked here.
    `if_unusable`: what the person reads when there is none.

    Never inside a transaction (`spending.reserve` refuses). One retry, each try paid for on its
    own; the SDK's retries are off, because they would hide a call that may have cost money."""
    anthropic = _sdk()
    body = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": _blocks(content)}],
        "output_config": {
            "effort": effort,
            "format": {"type": "json_schema", "schema": schema},
        },
    }
    texts = [system, json.dumps(schema), *(c for c in content if isinstance(c, str))]
    size = sum(len(t.encode()) for t in texts)
    pictures = sum(isinstance(c, Picture) for c in content)
    most = highest(model, pictures, size, max_tokens)

    began = time.monotonic()
    with _http() as http:
        claude = anthropic.Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            base_url=ADDRESS,
            timeout=SECONDS,
            max_retries=0,
            default_headers={"User-Agent": user_agent()},
            http_client=http,
        )
        call = spending.reserve(profile, purpose, model, most)
        answer = _send(claude, body, call, if_unusable)
        if isinstance(answer, _Failed) and answer.pause is not None:
            if time.monotonic() - began <= RETRY_WITHIN:
                _pause(answer.pause)
                call = spending.reserve(profile, purpose, model, most, retry=True)
                answer = _send(claude, body, call, if_unusable)
    if isinstance(answer, _Failed):
        raise answer.error
    return answer


@dataclass(frozen=True)
class _Failed:
    error: LedgerError
    pause: float | None = None  # seconds before another try can help


def _send(
    claude: anthropic.Anthropic, body: dict, call, if_unusable: str
) -> dict[str, Any] | _Failed:
    anthropic = _sdk()
    try:
        message = claude.messages.create(**body)
    except anthropic.APITimeoutError:
        # Another try would take as long, and both may have cost money.
        return _failed(call, "timeout", LedgerError("ai_timeout", TOO_LONG))
    except anthropic.APIStatusError as exc:
        return _refused(call, exc)
    except anthropic.APIConnectionError:
        return _failed(call, "connection", LedgerError("ai_failed", NOT_NOW), pause=PAUSE)
    except Exception as exc:
        # An answer the SDK cannot read, or a bug. Its text may hold the request.
        return _failed(call, type(exc).__name__, LedgerError("ai_failed", NOT_NOW))
    return _read(call, message, if_unusable)


def _refused(call, exc: anthropic.APIStatusError) -> _Failed:
    status = exc.status_code
    pause = None
    if status >= 500:
        pause = PAUSE
    elif status == 429:
        # Without the header it is the spending limit at Anthropic, and waiting does not help.
        asked = exc.response.headers.get("retry-after", "")
        if asked.isascii() and asked.isdigit() and int(asked) <= LONGEST_PAUSE:
            pause = float(asked)
    error = (
        LedgerError("ai_busy", TOO_MANY) if status in BUSY else LedgerError("ai_failed", NOT_NOW)
    )
    return _failed(
        call, f"http_{status}", error, free=status in FREE, pause=pause, request=exc.request_id
    )


def _failed(
    call,
    outcome: str,
    error: LedgerError,
    *,
    free: bool = False,
    pause: float | None = None,
    request: str | None = None,
) -> _Failed:
    log.error("Claude: call %d failed: %s, request %s", call.pk, outcome, request)
    spending.fail(call, outcome, free=free)
    return _Failed(error, pause)


def _read(call, message: anthropic.types.Message, if_unusable: str) -> dict[str, Any] | _Failed:
    used = message.usage
    usage = Usage(
        input=used.input_tokens,
        cache_write=used.cache_creation_input_tokens or 0,
        cache_read=used.cache_read_input_tokens or 0,
        output=used.output_tokens,
    )
    found = None
    if message.stop_reason == "end_turn":
        texts = [b.text for b in message.content if b.type == "text"]
        try:
            found = json.loads(texts[-1]) if texts else None
        except ValueError:
            found = None
    if isinstance(found, dict):
        spending.settle(call, usage)
        return found
    # Cut off, refused, or not JSON.
    outcome = "broken" if message.stop_reason == "end_turn" else str(message.stop_reason)
    log.error("Claude: call %d gave no answer: %s", call.pk, outcome)
    spending.settle(call, usage, outcome=outcome[:40])
    return _Failed(unusable(if_unusable))


def unusable(text: str) -> LedgerError:
    return LedgerError("ai_answer_unusable", text)
