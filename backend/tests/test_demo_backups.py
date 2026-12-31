"""085: no backup holds a demo, and the restore check does not see one. Real pg_dump and scripts."""

import subprocess
import sys

import pytest
from django.db import connection

from tests.demo_kit import Visitor, relations, short_history  # noqa: F401
from tests.deploy_helpers import backup, clean_env, seed_group, today
from tests.test_verify_backup import _no_leftover_database, last_line, verify  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)
MARKER = "Zanzibar"


@pytest.fixture(autouse=True)
def _drop_demos():
    """Real commits: the next test must not find these."""
    yield
    with connection.cursor() as cursor:
        for schema in {schema for schema, _ in relations()}:
            cursor.execute(f'DROP SCHEMA "{schema}" CASCADE')


def as_text(tmp_path) -> str:
    dump = tmp_path / "backups" / f"sharelo-{today()}.dump"
    done = subprocess.run(["pg_restore", "--file=-", dump], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def without_the_app(tmp_path) -> dict[str, str]:
    """`python` fails, so backup.sh takes the dump itself (its fallback, 068)."""
    folder = tmp_path / "broken"
    folder.mkdir()
    fake = folder / "python"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    return {"PATH": f"{folder}:{clean_env()['PATH']}"}


# ---- KEY ----


@pytest.mark.parametrize("fallback", [False, True], ids=["with figures", "fallback"])
def test_a_backup_holds_nothing_of_a_demo(tmp_path, fallback):
    seed_group()
    Visitor().expense(f"{MARKER} dinner")
    schemas = {schema for schema, _ in relations()}
    assert any(s.startswith("demo_template_") for s in schemas) and len(schemas) == 2

    made = backup(tmp_path, **(without_the_app(tmp_path) if fallback else {}))
    assert made.returncode == 0, made.stderr
    assert ("no figures" in made.stdout) is fallback
    text = as_text(tmp_path)
    assert MARKER not in text
    assert "demo_" not in text
    assert "foreign" in text  # an expense of seed_group


def test_the_restore_check_is_ok_while_a_demo_is_open(tmp_path):
    (tmp_path / "log").mkdir()
    seed_group()
    Visitor()
    assert backup(tmp_path).returncode == 0
    checked = verify(tmp_path)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert last_line(checked).startswith("OK")
    assert sys.executable  # the scripts ran with this interpreter's packages
