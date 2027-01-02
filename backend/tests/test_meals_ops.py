"""096: the production check that measures the speed finds what it is meant to find."""

import re
from pathlib import Path

import pytest
from django.db import connection

from ai.models import AiCall
from tests.ai_kit import ready, send_photo
from tests.meals_kit import answers, ask, ing, meal
from tests.pantry_kit import pack

pytestmark = [pytest.mark.django_db, pytest.mark.reads_docs]
OPS = Path(__file__).parents[2] / "docs/ops.md"


def test_the_documented_query_finds_the_calls_for_meals_only(world, claude):
    ready(world.a)
    ann = world.login(world.a)
    send_photo(ann, world.home)  # a call for a receipt, which must not be counted
    pack(world.home, "p", "Penne")
    answers(claude, [meal(t, ing("pasta", "Penne")) for t in ("One", "Two")])
    assert ask(ann, world.home).status_code == 200
    assert [c.purpose for c in AiCall.objects.order_by("id")] == ["receipt", "meals"]
    started = AiCall.objects.get(purpose="meals").created_at
    AiCall.objects.filter(purpose="meals").update(finished_at=started.replace(microsecond=0))
    AiCall.objects.filter(purpose="meals").update(created_at=started.replace(microsecond=0))
    with connection.cursor() as cursor:
        cursor.execute("UPDATE ai_aicall SET finished_at = created_at + interval '20 seconds'")
        [query] = re.findall(r'"(SELECT outcome, .* FROM ai_aicall .*)"', OPS.read_text())
        cursor.execute(query)
        columns = [c.name for c in cursor.description]
        rows = cursor.fetchall()
    assert columns == ["outcome", "tokens_out", "seconds", "tokens_per_s"]
    assert [tuple(map(str, r)) for r in rows] == [("", "2000", "20.0", "100")]
