"""One state of the database for a whole answer (072, 078; ADR 031)."""

import contextlib
from collections.abc import Iterator

from django.db import connection, transaction


@contextlib.contextmanager
def one_moment() -> Iterator[None]:
    """Every read inside sees the same state: an edit in between cannot give a row whose shares
    do not add up to its amount."""
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost:  # Postgres refuses it once the transaction has read something
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield
