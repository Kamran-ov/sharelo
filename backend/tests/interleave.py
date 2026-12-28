"""A write that commits between two statements of a read (ticket 078).

`sweep` repeats a read once per statement it makes; each time a second connection commits a write
right after that statement. The caller compares the answer with the ones before and after.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.db import connection


def backend_pid() -> int:
    connection.ensure_connection()
    return connection.connection.info.backend_pid


class WriteAfter:
    """An `execute_wrapper`: after statement `position` (from 0), run `write` in a thread, so on
    its own connection, and wait until it has committed."""

    def __init__(self, position: int | None, write: Callable[[], object] | None = None):
        self.position, self.write = position, write
        self.statements = 0
        self.writer_pid: int | None = None
        self.error: BaseException | None = None

    def __call__(self, execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if self.statements == self.position:
            thread = threading.Thread(target=self._run, daemon=True)
            thread.start()
            thread.join(20)
            assert not thread.is_alive(), f"the write waits for a lock taken before: {sql}"
        self.statements += 1
        return result

    def _run(self) -> None:
        try:
            self.write()
            assert connection.get_autocommit() and not connection.in_atomic_block  # committed
            self.writer_pid = backend_pid()
        except BaseException as exc:  # surfaced by `read_with_write`, not lost in the thread
            self.error = exc
        finally:
            connection.close()


def count_statements(read: Callable[[], object]) -> int:
    counter = WriteAfter(None)
    with connection.execute_wrapper(counter):
        read()
    return counter.statements


def read_with_write(read: Callable[[], Any], write: Callable[[], object], position: int) -> Any:
    hook = WriteAfter(position, write)
    with connection.execute_wrapper(hook):
        answer = read()
    if hook.error is not None:
        raise hook.error
    assert hook.writer_pid is not None, f"no write ran after statement {position}"
    assert hook.writer_pid != backend_pid(), "the write used the reader's connection"
    return answer


@dataclass(frozen=True)
class Step:
    position: int
    before: Any
    during: Any
    after: Any

    @property
    def is_mixed(self) -> bool:
        return self.during not in (self.before, self.after)


def sweep(read: Callable[[], Any], prepare: Callable[[], Callable[[], object]]) -> list[Step]:
    """`prepare` puts the data back to the start and returns the write."""
    prepare()
    steps = []
    for position in range(count_statements(read)):
        write = prepare()
        before = read()
        during = read_with_write(read, write, position)
        after = read()
        assert before != after, "the write does not change the answer, so it proves nothing"
        steps.append(Step(position, before, during, after))
    assert steps
    return steps
