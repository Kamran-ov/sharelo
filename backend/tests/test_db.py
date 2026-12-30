import pytest
from django.db import connection


@pytest.mark.django_db
def test_database_is_postgres():
    assert connection.vendor == "postgresql"
    with connection.cursor() as cursor:
        cursor.execute("SELECT version()")
        assert "PostgreSQL" in cursor.fetchone()[0]


@pytest.mark.django_db
def test_test_tables_are_left_alone_by_autovacuum():
    """089: it would tell the planner that a test's uncommitted rows are not there."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT relname, coalesce(reloptions, '{}') FROM pg_class"
            " WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
        )
        tables = dict(cursor.fetchall())
    assert "ledger_expense" in tables
    # A migration test that ran before may have made a table again; those are few and small.
    left = [name for name, options in tables.items() if "autovacuum_enabled=false" not in options]
    assert len(left) < len(tables) / 4, left
