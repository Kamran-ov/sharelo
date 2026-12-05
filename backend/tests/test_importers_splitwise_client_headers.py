"""048: what every request to Splitwise carries, and how Splitwise's refusals are named.

Splitwise's edge answers 403 to urllib's default `Python-urllib/3.x` User-Agent. The `_open`
stubs of 046 saw the `Request` before urllib added that default, so the missing header was
invisible; test 2 here looks at what urllib actually puts on the wire."""

import email.message
import io
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import urllib.response

import pytest

from importers.splitwise import client as client_module
from importers.splitwise.client import PAGE_SIZE, SplitwiseClient
from ledger.errors import LedgerError

KEY = "sw-live-key-0c1d2e3f4a5b6c7d8e9f"


def answer(path: str, query: dict) -> dict:
    if path == "get_current_user":
        return {"user": {"id": 1}}
    if path == "get_groups":
        return {"groups": []}
    if path.startswith("get_group/"):
        return {"group": {"id": 7}}
    if path == "get_categories":
        return {"categories": []}
    if path == "get_expenses":
        offset = int(query["offset"][0])
        return {"expenses": [{"id": i} for i in range(PAGE_SIZE)] if offset == 0 else []}
    raise AssertionError(path)


def split(url: str) -> tuple[str, dict]:
    parts = urllib.parse.urlparse(url)
    return parts.path.removeprefix("/api/v3.0/"), urllib.parse.parse_qs(parts.query)


def call_everything(client: SplitwiseClient) -> None:
    client.get_current_user()
    client.get_groups()
    client.get_group(7)
    client.get_categories()
    client.get_expenses(7)  # two pages


def http_error(status: int, body: bytes = b"{}") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://secure.splitwise.com/x", status, "error", email.message.Message(), io.BytesIO(body)
    )


def failing_on(monkeypatch, failing_path: str, status: int, body: bytes = b"{}") -> None:
    def fake_open(request):
        path, query = split(request.full_url)
        if path.startswith(failing_path):
            raise http_error(status, body)
        return json.dumps(answer(path, query))

    monkeypatch.setattr(client_module, "_open", fake_open)


def call(method: str):
    client = SplitwiseClient(KEY)
    return {
        "get_current_user": client.get_current_user,
        "get_groups": client.get_groups,
        "get_group": lambda: client.get_group(7),
        "get_categories": client.get_categories,
        "get_expenses": lambda: client.get_expenses(7),
    }[method]()


# ---- headers ----


def test_every_splitwise_request_sends_a_sharelo_user_agent(monkeypatch):
    """KEY (048): without an explicit User-Agent urllib sends `Python-urllib/3.x`, which
    Splitwise refuses with 403 in production."""
    seen: list[urllib.request.Request] = []

    def fake_open(request):
        seen.append(request)
        return json.dumps(answer(*split(request.full_url)))

    monkeypatch.setattr(client_module, "_open", fake_open)
    call_everything(SplitwiseClient(KEY))
    assert len(seen) == 6
    for request in seen:
        agent = request.get_header("User-agent")
        assert agent is not None and agent.startswith("Sharelo/"), request.full_url
        assert "Python-urllib" not in agent
        assert request.get_header("Accept") == "application/json"


class WireRecorder(urllib.request.HTTPSHandler):
    """Runs after urllib's own request preprocessing (`do_request_` adds the opener's default
    headers), records the headers that would be sent, answers without a socket."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[dict[str, str]] = []

    def https_open(self, req):
        self.sent.append(dict(req.header_items()))
        body = json.dumps(answer(*split(req.full_url))).encode()
        response = urllib.response.addinfourl(
            io.BytesIO(body), email.message.Message(), req.full_url, code=200
        )
        response.msg = "OK"
        return response


def test_wire_user_agent_is_not_urllibs_default(monkeypatch):
    recorder = WireRecorder()
    opener = urllib.request.build_opener(recorder)
    assert ("User-agent", opener.addheaders[0][1]) == opener.addheaders[0]  # urllib's default
    assert opener.addheaders[0][1].startswith("Python-urllib")
    monkeypatch.setattr(urllib.request, "_opener", opener)
    call_everything(SplitwiseClient(KEY))
    assert len(recorder.sent) == 6
    for headers in recorder.sent:
        assert headers["User-agent"].startswith("Sharelo/")
        assert headers["Accept"] == "application/json"


def test_user_agent_carries_the_app_version(settings):
    settings.SHARELO_COMMIT = "0123456789abcdef"
    assert client_module.user_agent() == (
        "Sharelo/0123456789ab (+https://github.com/Kamran-ov/sharelo)"
    )
    settings.SHARELO_COMMIT = ""
    assert client_module.user_agent() == "Sharelo/dev (+https://github.com/Kamran-ov/sharelo)"


# ---- refusals ----


@pytest.mark.parametrize("method", ["get_current_user", "get_groups", "get_group", "get_expenses"])
def test_403_is_forbidden_not_group_not_found(monkeypatch, method):
    failing_on(monkeypatch, method, 403)
    with pytest.raises(LedgerError) as err:
        call(method)
    assert err.value.code == "splitwise_forbidden"
    assert err.value.message == "Splitwise refused the request (403)"
    assert KEY not in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__


@pytest.mark.parametrize("method", ["get_group", "get_expenses"])
def test_404_on_a_group_call_is_group_not_found(monkeypatch, method):
    failing_on(monkeypatch, method, 404)
    with pytest.raises(LedgerError) as err:
        call(method)
    assert err.value.code == "splitwise_group_not_found"


@pytest.mark.parametrize("method", ["get_current_user", "get_groups", "get_categories"])
def test_404_on_a_user_call_is_unavailable(monkeypatch, method):
    failing_on(monkeypatch, method, 404)
    with pytest.raises(LedgerError) as err:
        call(method)
    assert err.value.code == "splitwise_unavailable"


@pytest.mark.parametrize(
    "body",
    [
        KEY.encode() + b"a" * 200,  # key at the start
        b"x" * 100 + KEY.encode() + b"y" * 200,  # key straddles the 120-character cut
        b"z" * 300,
    ],
    ids=["key-first", "key-straddles-cut", "no-key"],
)
def test_403_logs_body_prefix_without_the_key(monkeypatch, caplog, body):
    failing_on(monkeypatch, "get_current_user", 403, body)
    with caplog.at_level(logging.WARNING, logger="importers.splitwise.client"):
        with pytest.raises(LedgerError):
            call("get_current_user")
    records = [r for r in caplog.records if r.name == "importers.splitwise.client"]
    assert len(records) == 1
    message = records[0].getMessage()
    prefix = message.removeprefix("splitwise 403 on get_current_user: ")
    assert prefix != message
    assert len(prefix) == 120  # every body here is longer than 120 characters
    assert KEY not in message and KEY[:8] not in message
    assert prefix == body.decode().replace(KEY, "<key>")[:120]


def test_403_with_an_unreadable_body_still_maps(monkeypatch, caplog):
    class Broken(io.BytesIO):
        def read(self, *args):
            raise OSError("reset")

    def fake_open(request):
        raise urllib.error.HTTPError(
            request.full_url, 403, "error", email.message.Message(), Broken()
        )

    monkeypatch.setattr(client_module, "_open", fake_open)
    with caplog.at_level(logging.WARNING, logger="importers.splitwise.client"):
        with pytest.raises(LedgerError) as err:
            call("get_current_user")
    assert err.value.code == "splitwise_forbidden"
    assert "<unreadable>" in caplog.text
