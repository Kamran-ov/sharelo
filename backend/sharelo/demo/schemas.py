"""The one place that creates, lists, enters and drops the schemas of demos (085, ADR 040).

A demo is a Postgres schema with a copy of all our tables. Inside, `search_path` is this schema
alone (Postgres adds only `pg_catalog`), so every name in our code means the demo's own table and
one that exists only in `public` is an error.

There is no table about demos in `public`: what must be known is the comment on the schema, so it
goes with the demo and is in no backup.
"""

import contextlib
import datetime
import hashlib
import json
import logging
import re
import threading
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass

from django.db import connection
from django.db.backends.signals import connection_created
from django.dispatch import receiver

log = logging.getLogger(__name__)

PUBLIC = "public"
_DEMO = re.compile(r"demo_[0-9a-f]{32}")
_TEMPLATE = re.compile(r"demo_template_\d{8}_[0-9a-f]{8}")
# Ids made in a demo start here, so a small id from the real app is never one of the demo's own.
FIRST_ID = 1_000_000_000
# The migrations table is about the real schema; a session belongs to a real browser.
NOT_COPIED = {"django_migrations"}
_LOCK = 850_085  # any number nobody else uses; taken for making, counting and dropping

_state = threading.local()


@dataclass(frozen=True)
class Demo:
    schema: str
    made_at: datetime.datetime
    network: str
    state: str


def _checked(name: str) -> str:
    """The only names that get into SQL here, already quoted."""
    if name != PUBLIC and not _DEMO.fullmatch(name) and not _TEMPLATE.fullmatch(name):
        raise ValueError(f"not the schema of a demo: {name!r}")
    return f'"{name}"'


def name_for(key: str) -> str:
    """The database holds a hash, so nobody who reads it can open a demo."""
    return "demo_" + hashlib.sha256(key.encode()).hexdigest()[:32]


def template_name(day: datetime.date, state: str) -> str:
    return f"demo_template_{day:%Y%m%d}_{state}"


# ---- being inside ----


def current() -> str | None:
    """The demo this thread works in."""
    return getattr(_state, "schema", None)


def _enter(target, name: str) -> None:
    with target.cursor() as cursor:
        cursor.execute(f"SET search_path TO {_checked(name)}")


@receiver(connection_created)
def _enter_again(sender, connection, **kwargs) -> None:
    """A connection that is replaced in the middle of a request starts in `public`."""
    name = current()
    if name is not None:
        _enter(connection, name)


@contextlib.contextmanager
def inside(name: str) -> Iterator[None]:
    """Everything this thread asks the database is about this demo."""
    if current() is not None:
        raise RuntimeError("already inside a demo")
    _checked(name)
    _state.schema = name
    try:
        _enter(connection, name)
        yield
    finally:
        _state.schema = None
        _leave()


def _leave() -> None:
    if connection.connection is None:
        return
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET search_path TO DEFAULT")
    except Exception:
        # Never hand this connection to the next request: a new one starts in `public`.
        log.exception("leaving a demo failed; the connection is closed")
        connection.close()


# ---- making and dropping ----


def lock() -> None:
    """Until the end of the transaction: one start, count or drop at a time."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK])


def migration_state() -> str:
    """Changes with every migration: older demos have tables in the old form."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*), max(id) FROM public.django_migrations")
        return hashlib.sha256(repr(cursor.fetchone()).encode()).hexdigest()[:8]


def copy(source: str, target: str, rows: Mapping[str, str] | None = None) -> None:
    """A schema with all tables of `source`, their indexes, constraints and sequences under the
    same names (our code tells violations apart by name). `rows`: table → condition for the rows to
    copy, None = all of them. Call inside a transaction."""
    src, dst = _checked(source), _checked(target)
    with connection.cursor() as cursor:

        def ask(sql: str, *params) -> list[tuple]:
            cursor.execute(sql, params or None)
            return cursor.fetchall()

        def run(statements: Collection[str]) -> None:
            if statements:
                cursor.execute(";\n".join(statements))

        def moved(definition: str) -> str:
            # Written with an empty path, so every name in it has its schema.
            return definition.replace(f" {source}.", f" {dst}.", 1)

        quoted = connection.ops.quote_name
        names = [
            name
            for (name,) in ask(
                "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = %s ORDER BY 1",
                source,
            )
            if name not in NOT_COPIED
        ]
        # Set back below; SET LOCAL ends with the transaction, which may be the caller's.
        before = ask("SELECT current_setting('search_path')")[0][0]
        cursor.execute("SET LOCAL search_path TO ''")

        run([f"CREATE SCHEMA {dst}"])
        run(
            [
                f"CREATE TABLE {dst}.{quoted(n)} "
                f"(LIKE {src}.{quoted(n)} INCLUDING ALL EXCLUDING INDEXES)"
                for n in names
            ]
        )
        run(
            [
                f"INSERT INTO {dst}.{quoted(n)} OVERRIDING SYSTEM VALUE "
                f"SELECT * FROM {src}.{quoted(n)}{'' if rows is None else ' WHERE ' + rows[n]}"
                for n in names
                if rows is None or n in rows
            ]
        )
        keys = ask(
            "SELECT t.relname, c.conname, pg_get_constraintdef(c.oid), c.contype = 'f' "
            "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
            "WHERE t.relnamespace = %s::regnamespace AND c.contype IN ('p', 'u', 'x', 'f') "
            "AND t.relname = ANY(%s) ORDER BY 4, 1, 2",
            src,
            names,
        )
        run(
            [
                f"ALTER TABLE {dst}.{quoted(table)} ADD CONSTRAINT {quoted(name)} "
                + (moved(definition) if foreign else definition)
                for table, name, definition, foreign in keys
                if not foreign
            ]
        )
        indexes = ask(
            "SELECT pg_get_indexdef(i.indexrelid) FROM pg_index i "
            "JOIN pg_class t ON t.oid = i.indrelid "
            "WHERE t.relnamespace = %s::regnamespace AND t.relname = ANY(%s) AND NOT EXISTS "
            "(SELECT FROM pg_constraint c WHERE c.conindid = i.indexrelid AND c.contype <> 'f') "
            "ORDER BY 1",
            src,
            names,
        )
        run([moved(definition) for (definition,) in indexes])
        run(
            [
                f"ALTER TABLE {dst}.{quoted(table)} ADD CONSTRAINT {quoted(name)} "
                + definition.replace(f"REFERENCES {source}.", f"REFERENCES {dst}.", 1)
                for table, name, definition, foreign in keys
                if foreign
            ]
        )
        counted = ask(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND is_identity = 'YES'",
            target,
        )
        last = ask(
            " UNION ALL ".join(
                f"SELECT '{table}', '{column}', max({quoted(column)}) FROM {dst}.{quoted(table)}"
                for table, column in counted
            )
        )
        run(
            [
                f"ALTER TABLE {dst}.{quoted(table)} ALTER COLUMN {quoted(column)} "
                f"RESTART WITH {max(FIRST_ID, (value or 0) + 1)}"
                for table, column, value in last
            ]
        )
        cursor.execute("SELECT set_config('search_path', %s, true)", [before])


def note(name: str, made_at: datetime.datetime, network: str, state: str) -> None:
    text = json.dumps({"made": made_at.isoformat(), "network": network, "state": state})
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT format('COMMENT ON SCHEMA %%I IS %%L', %s::text, %s::text)", [name, text]
        )
        cursor.execute(cursor.fetchone()[0])


def _read(name: str, comment: str | None) -> Demo | None:
    try:
        said = json.loads(comment or "")
        made = datetime.datetime.fromisoformat(said["made"])
        return Demo(name, made, said["network"], said["state"])
    except (ValueError, KeyError, TypeError):
        return None


def _names(like: re.Pattern) -> list[tuple[str, str | None]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT nspname, obj_description(oid, 'pg_namespace') FROM pg_namespace "
            "WHERE starts_with(nspname, 'demo_') ORDER BY 1"
        )
        return [row for row in cursor.fetchall() if like.fullmatch(row[0])]


def demos() -> list[Demo]:
    """Every demo of a visitor. One whose comment cannot be read counts as very old, so it goes."""
    never = datetime.datetime(2000, 1, 1, tzinfo=datetime.UTC)
    return [_read(n, c) or Demo(n, never, "", "") for n, c in _names(_DEMO)]


def find(name: str) -> Demo | None:
    _checked(name)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT obj_description(oid, 'pg_namespace') FROM pg_namespace WHERE nspname = %s",
            [name],
        )
        row = cursor.fetchone()
    return _read(name, row[0]) if row else None


def templates() -> list[str]:
    return [name for name, _ in _names(_TEMPLATE)]


def exists(name: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", [name])
        return cursor.fetchone() is not None


def drop(name: str) -> None:
    if name == PUBLIC:
        raise ValueError("never the real tables")
    with connection.cursor() as cursor:
        # Foreign keys not checked yet in this transaction would forbid it.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE; SET CONSTRAINTS ALL DEFERRED")
        cursor.execute(f"DROP SCHEMA IF EXISTS {_checked(name)} CASCADE")
