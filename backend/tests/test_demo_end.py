"""085: a demo ends after 24 hours and leaves nothing."""

import datetime

import pytest
import time_machine
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from tests.demo_kit import (  # noqa: F401
    Visitor,
    contents,
    relations,
    short_history,
    visitors_relations,
)

pytestmark = pytest.mark.django_db

DAY = datetime.timedelta(hours=24)
MINUTE = datetime.timedelta(minutes=1)


def use(visitor: Visitor) -> None:
    visitor.expense("Zanzibar dinner")
    visitor.ok("POST", "groups/", {"name": "Zanzibar", "currency": "EUR"})
    parent = visitor.ok("GET", "categories/")[0]["id"]
    visitor.ok("POST", "categories/", {"name": "Zanzibar", "parent": parent})


# ---- KEY ----


def test_after_24_hours_nothing_of_a_demo_is_left():
    start = timezone.now()
    public = contents()
    assert visitors_relations() == []
    with time_machine.travel(start, tick=False):
        visitor = Visitor()
        use(visitor)
        assert len(visitors_relations()) > 200
        assert contents() == public  # it wrote nothing outside itself either
    with time_machine.travel(start + DAY - MINUTE, tick=False):
        call_command("demos")
        assert visitor.get("groups/").status_code == 200
    with time_machine.travel(start + DAY, tick=False):
        # Access ends at once, also before the job runs.
        r = visitor.get("groups/")
        assert (r.status_code, r.json()["code"]) == (410, "demo_ended")
        call_command("demos")
    assert visitors_relations() == []
    assert contents() == public


def test_yesterdays_data_goes_and_running_demos_stay():
    start = timezone.now()
    with time_machine.travel(start, tick=False):
        visitor = Visitor()
        first = {schema for schema, _ in relations("demo_template_")}
    with time_machine.travel(start + DAY - MINUTE, tick=False):
        call_command("demos")
        second = {schema for schema, _ in relations("demo_template_")}
        assert visitor.get("groups/").status_code == 200
    assert len(first) == len(second) == 1
    assert first != second


def test_a_migration_ends_demos():
    visitor = Visitor()
    assert visitor.get("groups/").status_code == 200
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO django_migrations (app, name, applied) VALUES ('ledger', '9999', now())"
        )
    r = visitor.get("groups/")
    assert (r.status_code, r.json()["code"]) == (410, "demo_ended")
    call_command("demos")
    assert visitors_relations() == []
    # And the next one is made from tables in the new form.
    assert Visitor(visitor.client).get("groups/").status_code == 200


def test_starting_a_demo_drops_ended_ones():
    start = timezone.now()
    with time_machine.travel(start, tick=False):
        Visitor()
        old = {schema for schema, _ in visitors_relations()}
    with time_machine.travel(start + DAY, tick=False):
        Visitor()
        assert old.isdisjoint({schema for schema, _ in visitors_relations()})


def test_an_old_demo_raises_the_alarm(tmp_path):
    from ledger.services import backup_watch

    start = timezone.now()
    with time_machine.travel(start, tick=False):
        Visitor()
    said = "is still there, but the privacy page says 24 hours"

    def found(after: datetime.timedelta) -> list[str]:
        return [p for p in backup_watch.kept_too_long(tmp_path, "", start + after) if said in p]

    assert found(DAY + 59 * MINUTE) == []
    assert len(found(DAY + 61 * MINUTE)) == 1
