"""Waits a fixed time for work that may never end."""

import contextvars
import os
import sys
import threading
from collections.abc import Callable
from typing import NoReturn


class OverdueError(Exception):
    """The work did not end in time. Its thread is still running."""


_overdue: list[threading.Thread] = []


def leave(code: int) -> NoReturn:
    """End the program, even while overdue work is still running.

    LangChain waits in threads that Python joins before it ends, so a model that
    never answers would keep the program open after its time is up.
    """
    if any(thread.is_alive() for thread in _overdue):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)


def within[T](seconds: float, work: Callable[[], T]) -> T:
    """Return what `work` returns, raise what it raises, or give up on it.

    The timeouts of HTTP clients count each read, or each try, so an answer that
    drips or a request repeated by a provider's package can outlast them.
    """
    results: list[T] = []
    errors: list[BaseException] = []
    context = contextvars.copy_context()

    def run() -> None:
        try:
            results.append(context.run(work))
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    if results:
        return results[0]
    if errors:
        raise errors[0]
    _overdue.append(thread)
    raise OverdueError
