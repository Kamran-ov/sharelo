"""095 KEY 3: calls at the same moment cannot pass the month's money together."""

import threading

import pytest
from django.db import connection

from tests import ai_kit
from tests.ai_kit import ready, send_photo
from tests.conftest import World
from tests.receipts_kit import photo


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
@pytest.mark.serial
def test_ten_calls_at_once_with_money_for_three(claude, settings, monkeypatch):
    from ai import spending
    from ai.models import AiCall

    world = World()
    ready(world.a)
    # Or the limit of calls at once would hide the money.
    monkeypatch.setattr(spending, "AT_ONCE", 100)
    settings.AI_CALLS_PER_DAY = 100
    # What one call can cost at most, from a first one that is then forgotten.
    assert send_photo(world.login(world.a), world.home, photo(900, 900)).status_code == 200
    highest = AiCall.objects.get().highest_nano
    AiCall.objects.all().delete()
    claude.requests.clear()
    monkeypatch.setattr(spending, "month_limit_nano", lambda: 3 * highest + highest // 2)

    start, decided = threading.Barrier(10), threading.Semaphore(0)
    all_decided = threading.Event()
    answers = []

    def hold(request):
        """Claude answers nobody before every thread was let through or refused."""
        decided.release()
        all_decided.wait(20)
        return ai_kit.message(ai_kit.receipt())

    claude.answers(hold)
    photos = [photo(900, 901 + n) for n in range(10)]  # different ones, or they would be one call

    def run(raw: bytes):
        client = world.login(world.a)
        start.wait(timeout=20)
        answer = send_photo(client, world.home, raw)
        if answer.status_code != 200:
            decided.release()
        answers.append((answer.status_code, answer.json().get("code", "")))
        connection.close()

    threads = [threading.Thread(target=run, args=(raw,)) for raw in photos]
    _ = [t.start() for t in threads]
    assert all(decided.acquire(timeout=20) for _ in range(10))
    out_together = len(claude.requests)
    all_decided.set()
    _ = [t.join(30) for t in threads]
    assert out_together == len(claude.requests) == 3
    assert sorted(answers) == [(200, "")] * 3 + [(429, "ai_month_limit")] * 7
    assert AiCall.objects.count() == 3
