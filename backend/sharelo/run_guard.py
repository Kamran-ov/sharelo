"""Ticket 037: refuse to start a test run while another run holds its databases.

Two `make test` runs on one Postgres (builder, reviewer, laptop) share `test_sharelo` and
`test_sharelo_gw<N>`; with `--create-db` the second run drops the first one's databases and the
first sees random reds that CLAUDE.md rule 6 would then call regressions. The same holds for
`make e2e` (`e2e_prepare` drops the worker databases WITH (FORCE)).

Raw psycopg only: at pytest session start the ORM is blocked, and a guard that swallowed that
error would always pass (tabloto's first version did).
"""

import os
import re
from dataclasses import dataclass

import psycopg

ALLOW_ENV = "SHARELO_ALLOW_CONCURRENT_TESTS"

HOLDERS_SQL = """
SELECT pid, datname, usename, coalesce(application_name, ''), coalesce(host(client_addr), 'local'),
       backend_start
FROM pg_stat_activity
WHERE pid <> pg_backend_pid() AND (datname = ANY(%s) OR datname ~ %s)
  AND backend_type = 'client backend'  -- 047: an autovacuum worker on a fresh db is no other run
ORDER BY datname, pid
"""


@dataclass(frozen=True)
class Holder:
    pid: int
    database: str
    user: str
    application: str
    client: str
    since: str


def allowed(environ: dict | None = None) -> bool:
    return (environ if environ is not None else os.environ).get(ALLOW_ENV, "") == "1"


def admin_connect(db: dict) -> psycopg.Connection:
    """A connection to the `postgres` maintenance database with the configured credentials."""
    return psycopg.connect(
        dbname="postgres",
        user=db.get("USER") or None,
        password=db.get("PASSWORD") or None,
        host=db.get("HOST") or None,
        port=db.get("PORT") or None,
        autocommit=True,
        connect_timeout=10,
    )


def holders(conn: psycopg.Connection, exact: list[str], pattern: str) -> list[Holder]:
    rows = conn.execute(HOLDERS_SQL, (exact, pattern)).fetchall()
    return [Holder(r[0], r[1], r[2], r[3], r[4], str(r[5])) for r in rows]


def pytest_names(db: dict) -> tuple[list[str], str]:
    """The databases a pytest run uses: `test_<NAME>` (or TEST.NAME) and its xdist clones."""
    base = (db.get("TEST") or {}).get("NAME") or f"test_{db['NAME']}"
    return [base], f"^{re.escape(base)}_gw[0-9]+$"


def e2e_names(base: str) -> tuple[list[str], str]:
    """`sharelo_e2e` and every `sharelo_w<N>_e2e` (sharelo.e2e.worker_database_name)."""
    stem = base[: -len("_e2e")]
    return [base], f"^{re.escape(stem)}_w[0-9]+_e2e$"


def refusal(found: list[Holder], what: str) -> str:
    databases = sorted({h.database for h in found})
    lines = [
        f"Another {what} is using its databases: {', '.join(databases)} "
        f"held by {len(found)} session(s):",
    ]
    lines += [
        f"  pid {h.pid} on {h.database} — user {h.user}, application {h.application or '-'}, "
        f"client {h.client}, since {h.since}"
        for h in found
    ]
    lines.append(
        "Starting now would drop or reset them under the other run and turn its tests red. "
        "Wait for it to finish (or stop it), or set "
        f"{ALLOW_ENV}=1 if you know these sessions are stale."
    )
    return "\n".join(lines)


def check(db: dict, exact: list[str], pattern: str, what: str, connect=None) -> str | None:
    """None when the run may start, otherwise the message to refuse with. Fails closed: if
    Postgres cannot be reached the run is refused too, never waved through."""
    if allowed():
        return None
    connect = connect or admin_connect  # looked up per call, so tests can stand in for it
    try:
        with connect(db) as conn:
            found = holders(conn, exact, pattern)
    except psycopg.Error as exc:
        return (
            f"run guard could not reach Postgres to check for another {what}: {exc}".strip()
            + f"\n(set {ALLOW_ENV}=1 to skip the check)"
        )
    return refusal(found, what) if found else None
