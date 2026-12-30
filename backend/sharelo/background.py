"""Work done after the answer (067): the reset mail, so its duration tells nobody whether the
address has an account. Only for something the person can simply ask for again: a restart in
between loses it."""

import threading
from collections.abc import Callable

from django.conf import settings
from django.db import connection, transaction

from sharelo.demo import schemas


def _spawn(work: Callable[[], None]) -> threading.Thread:
    def run() -> None:
        try:
            work()
        finally:
            # A thread gets its own connection; nobody else would ever close it.
            connection.close()

    # Not a daemon: a worker that stops waits for the mail being sent.
    thread = threading.Thread(target=run, name="sharelo-after-answer")
    thread.start()
    return thread


def after_answer(work: Callable[[], None]) -> None:
    """`work` must catch and log its own errors."""
    if schemas.current() is not None:
        # A new thread would start in the real tables (085).
        raise RuntimeError("nothing in a demo goes on after the answer")
    if settings.WORK_AFTER_ANSWER:
        transaction.on_commit(lambda: _spawn(work))
    else:
        work()
