import os
import subprocess
import sys

import pytest
from django.db import connection

from ledger.models import Category
from sharelo.pytest_docs_audit import ROOT

LAST_FIRST = """
import pytest
@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    items.reverse()
"""


def test_an_ordinary_test_after_a_transaction_test_finds_the_seeded_rows(tmp_path):
    """KEY (089). A `transaction=True` test empties the database. pytest-django runs those last,
    but with `--dist worksteal` a worker that is done gets ordinary tests of another one. Here
    the order is turned round for real, in a run of its own."""
    (tmp_path / "last_first.py").write_text(LAST_FIRST)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "--create-db", "-p", "last_first"]
        + ["-p", "no:cacheprovider", "-p", "no:xdist", "tests/test_db.py", "-k", "in_this_order"],
        cwd=ROOT / "backend",
        env={
            **os.environ,
            "PYTHONPATH": str(tmp_path),
            "TEST_DATABASE_NAME": f"{connection.settings_dict['NAME']}_order",
        },
        capture_output=True,
        text=True,
    )
    ran = [line.split("::")[1] for line in done.stdout.splitlines() if "::test_" in line][:2]
    assert [line.split()[0] for line in ran] == [
        "test_in_this_order_b_empties_the_database",
        "test_in_this_order_a_reads_the_seeds",
    ]
    assert done.returncode == 0, done.stdout[-3000:]


@pytest.mark.django_db
def test_in_this_order_a_reads_the_seeds():
    assert Category.objects.filter(name="Groceries").count() == 1
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*), count(DISTINCT (app_label, model)) FROM django_content_type"
        )
        rows, different = cursor.fetchone()
    assert rows == different > 20


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_in_this_order_b_empties_the_database():
    assert Category.objects.exists()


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
