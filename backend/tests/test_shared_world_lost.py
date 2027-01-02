"""A lost connection must not outlive its test (089, found in 094). Apart from test_shared_world.py,
because this test needs the database outside of the transaction that `django_db` opens."""

from django.db import connection

from ledger.models import Group
from tests.shared_world import STAGE, Stage


def test_no_dead_connection_is_left_for_a_test_without_a_database(_stage, django_db_blocker):
    with django_db_blocker.unblock():
        STAGE.leave()
        stage = Stage()
        stage._build(lambda: Group.objects.create(name="Shared", currency="EUR"), None)
        stage.key = ("a file", "small", None)
        stage.leave_if_lost()
        assert stage.key is not None  # nothing was lost, so the data stays for the next test

        connection.close()
        assert connection.connection.closed  # what such a test would have been given
        stage.leave_if_lost()
        assert (stage.key, connection.connection, connection.in_atomic_block) == (None, None, False)
        assert not Group.objects.filter(name="Shared").exists()
        connection.close()
