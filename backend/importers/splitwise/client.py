"""The only code that talks to Splitwise. Tests stub `_open`; no test touches the network.

The API key is a secret of the person importing (046, ADR 013): it lives in this object for one
request and is never logged, stored or put in an error message — `path` below never carries it
(it travels in the Authorization header).
"""

import datetime
import email.utils
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ledger.errors import LedgerError

BASE_URL = "https://secure.splitwise.com/api/v3.0/"
PAGE_SIZE = 100
TIMEOUT_SECONDS = 30
# Splitwise's edge answers 403 to urllib's default `Python-urllib/3.x` User-Agent (048).
USER_AGENT_URL = "https://github.com/Kamran-ov/sharelo"
LOG_BODY_CHARS = 120
_READ_BODY_BYTES = 4096

log = logging.getLogger(__name__)


def user_agent() -> str:
    from django.conf import settings

    version = (getattr(settings, "SHARELO_COMMIT", "") or "")[:12] or "dev"
    return f"Sharelo/{version} (+{USER_AGENT_URL})"


def _open(request: urllib.request.Request) -> str:
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - fixed https host
        return response.read().decode("utf-8")


class SplitwiseClient:
    def __init__(self, api_key: str) -> None:
        if not api_key or not api_key.strip():
            raise LedgerError("missing_api_key", "set SPLITWISE_API_KEY")
        self._api_key = api_key.strip()

    @classmethod
    def from_env(cls) -> "SplitwiseClient":
        return cls(os.environ.get("SPLITWISE_API_KEY", ""))

    def __repr__(self) -> str:
        return "SplitwiseClient(<key hidden>)"

    def _headers(self) -> dict[str, str]:
        # An explicit User-Agent also stops urllib's opener adding its own at send time.
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "User-Agent": user_agent(),
        }

    def _get(
        self, path: str, params: dict[str, Any] | None = None, *, group_call: bool = False
    ) -> dict[str, Any]:
        url = BASE_URL + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers=self._headers())
        try:
            text = _open(request)
        except urllib.error.HTTPError as exc:
            raise _http_error(exc, path, group_call=group_call, api_key=self._api_key) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", None) or type(exc).__name__
            raise LedgerError(
                "splitwise_unavailable", f"Splitwise did not answer ({reason} {path})"
            ) from None
        # parse_float=str: a JSON number never becomes a float; amounts stay exact strings.
        return json.loads(text, parse_float=str)

    def get_current_user(self) -> dict[str, Any]:
        return self._get("get_current_user")["user"]

    def get_groups(self) -> list[dict[str, Any]]:
        return self._get("get_groups")["groups"]

    def get_group(self, group_id: int) -> dict[str, Any]:
        return self._get(f"get_group/{int(group_id)}", group_call=True)["group"]

    def get_categories(self) -> list[dict[str, Any]]:
        return self._get("get_categories")["categories"]

    def get_expenses(self, group_id: int) -> list[dict[str, Any]]:
        """Every expense of the group, deleted ones included, paged until a short page."""
        out: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = self._get(
                "get_expenses",
                {"group_id": int(group_id), "limit": PAGE_SIZE, "offset": offset},
                group_call=True,
            )["expenses"]
            out.extend(page)
            if len(page) < PAGE_SIZE:
                return out
            offset += PAGE_SIZE


def retry_after_seconds(value: str | None, now: datetime.datetime | None = None) -> int | None:
    """`Retry-After` as whole seconds from now: integer seconds or an HTTP date; else None."""
    text = (value or "").strip()
    if not text:
        return None
    if text.isascii() and text.isdigit():
        return int(text)
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.UTC)
    now = now or datetime.datetime.now(datetime.UTC)
    return max(0, int((when - now).total_seconds()))


def _body_prefix(exc: urllib.error.HTTPError, api_key: str) -> str:
    """The first LOG_BODY_CHARS of the answer, key redacted BEFORE the cut so a key that
    straddles the cut cannot leave a partial key behind."""
    try:
        raw = exc.read(_READ_BODY_BYTES) or b""
    except Exception:  # noqa: BLE001 - a log line must never turn into a second failure
        return "<unreadable>"
    text = raw.decode("utf-8", errors="replace")
    if api_key:
        text = text.replace(api_key, "<key>")
    return text[:LOG_BODY_CHARS]


def _http_error(
    exc: urllib.error.HTTPError, path: str, *, group_call: bool = False, api_key: str = ""
) -> LedgerError:
    # `from None` at the raise: the HTTPError holds the request, and the request holds the key.
    if exc.code == 401:
        return LedgerError("splitwise_key_invalid", "Splitwise did not accept this API key")
    if exc.code == 403:
        log.warning("splitwise 403 on %s: %s", path, _body_prefix(exc, api_key))
        return LedgerError("splitwise_forbidden", "Splitwise refused the request (403)")
    if exc.code == 404 and group_call:
        return LedgerError("splitwise_group_not_found", f"Splitwise answered 404 {path}")
    if exc.code == 429:
        seconds = retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
        return LedgerError(
            "splitwise_rate_limited",
            "Splitwise is limiting requests",
            data={"retry_after_seconds": seconds},
        )
    return LedgerError("splitwise_unavailable", f"Splitwise answered {exc.code} {path}")


def client_for(api_key: str) -> "SplitwiseClient":
    """The one factory the views use. E2E mode serves recorded groups instead (docs/e2e.md)."""
    from django.conf import settings

    if settings.E2E:
        from .e2e_fake import E2EFakeClient

        return E2EFakeClient(api_key)  # type: ignore[return-value]
    return SplitwiseClient(api_key)
