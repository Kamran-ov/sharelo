"""095: Claude for tests. The real SDK runs; only the wire below it is replaced, so a test sees the
bytes that would have left the server. No test ever reaches the network (`conftest._no_claude`)."""

import json
import threading
import uuid
from collections.abc import Callable
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile

from tests.receipts_kit import photo

KEY = "sk-ant-api03-Zqxsecret"
USAGE = {"input_tokens": 6_000, "output_tokens": 2_000}


def line(product: str, printed: str = "", **over) -> dict[str, Any]:
    values = {"packs": 1, "size": "", "unit": "none", "food": True, "sure": True}
    return {"printed": printed or product.upper(), "product": product, **values, **over}


LINES = [
    line("Milk", "LATTE PS 1L", size="1", unit="l"),
    line("Pasta", "PENNE 500G", packs=2, size="500", unit="g"),
    line("Basil", "BASILICO", sure=False),
    line("Dish soap", "DETERSIVO PIATTI", food=False),
]


def receipt(lines: list | None = None, **over) -> dict[str, Any]:
    found = LINES if lines is None else lines
    return {"is_receipt": True, "total": "23.45", "currency": "EUR", "lines": found, **over}


def message(answer: Any, stop: str = "end_turn", usage: dict | None = None) -> dict[str, Any]:
    """What the API sends back. Haiku 5.5 thinks first, so the answer is not the first block."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": text},
        ],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": usage or USAGE,
    }


def refusal(status: int, kind: str, text: str = "no", headers: dict | None = None):
    return status, {"type": "error", "error": {"type": kind, "message": text}}, headers or {}


class FakeClaude:
    """`next` is what the coming requests get, in order; the last one stays. Each is an answer
    (dict), a (status, body, headers), an exception to raise, or a function of the request."""

    def __init__(self):
        self.requests: list = []
        self.next: list = [message(receipt())]
        self._lock = threading.Lock()

    def answers(self, *steps) -> None:
        self.next = list(steps)

    def __call__(self, request):
        import httpx2

        with self._lock:
            self.requests.append(request)
            step = self.next.pop(0) if len(self.next) > 1 else self.next[0]
        if isinstance(step, Callable):
            step = step(request)
        if isinstance(step, Exception):
            raise step
        status, body, headers = step if isinstance(step, tuple) else (200, step, {})
        return httpx2.Response(
            status, json=body, headers={"request-id": "req_1", **headers}, request=request
        )

    @property
    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests]


def install(monkeypatch, settings) -> FakeClaude:
    """A server with a key, and Claude behind it."""
    import anthropic
    import httpx2

    from ai import client

    fake = FakeClaude()
    settings.ANTHROPIC_API_KEY = KEY
    monkeypatch.setattr(client, "_pause", lambda seconds: None)
    monkeypatch.setattr(
        client,
        "_http",
        lambda: anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(fake)),
    )
    return fake


def switch_on(profile) -> None:
    """What the operator does on /admin/accounts/; and the groups of this person have a pantry."""
    from ledger.models import Group

    type(profile).objects.filter(pk=profile.pk).update(ai_allowed=True)
    Group.objects.filter(members__profile=profile).update(pantry_on=True)


def agree(profile) -> None:
    from ai import consent

    consent.agree(profile, consent.VERSION)


def ready(*profiles) -> None:
    for profile in profiles:
        switch_on(profile)
        agree(profile)


def stored_photo(group, member, category, raw: bytes | None = None, **over):
    """An expense with one receipt photo: (expense, receipt)."""
    import datetime
    import io

    from ledger.services import receipts
    from ledger.services.expenses import create_expense

    values = {
        "group": group,
        "description": "Market",
        "amount_cents": 2345,
        "currency": group.currency,
        "date": datetime.date(2026, 12, 30),
        "category": category,
        "payers": {member.id: 2345},
        "splits": {member.id: 2345},
        "split_type": "personal",
    }
    expense = create_expense(**{**values, **over})
    raw = raw or photo(1000, 1400)
    row, _ = receipts.add_receipt(group, expense.id, io.BytesIO(raw), len(raw), uuid.uuid4())
    return expense, row


def read_url(group, expense, row) -> str:
    return f"/api/groups/{group.id}/expenses/{expense.id}/receipts/{row.public_id}/read"


def new_url(group) -> str:
    return f"/api/groups/{group.id}/pantry/readings/"


def confirm_url(group, uid) -> str:
    return f"/api/groups/{group.id}/pantry/readings/{uid}/confirm"


def send_photo(client, group, raw: bytes | None = None, name: str = "r.jpg"):
    file = SimpleUploadedFile(name, raw or photo(1000, 1400))
    return client.post(new_url(group), {"file": file}, format="multipart")
