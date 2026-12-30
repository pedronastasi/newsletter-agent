"""Waits a fixed time for work that may never end."""

import contextvars
import threading
from collections.abc import Callable


class OverdueError(Exception):
    """The work did not end in time. Its thread is still running."""


_overdue: list[threading.Thread] = []


def work_is_left_running() -> bool:
    return any(thread.is_alive() for thread in _overdue)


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
