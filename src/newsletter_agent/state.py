"""Remembers the rewrites given up, and lets one run at a time use the file."""

import importlib
import os
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from newsletter_agent.backend import DeclineReason
from newsletter_agent.errors import RunError, UsageError, listed_rules
from newsletter_agent.facts import Strict
from newsletter_agent.store import written_beside


class AnotherRunError(Exception):
    """Another run is using the state file."""


class _GivenUp(Strict):
    id: int
    reason: DeclineReason


class _Saved(Strict):
    backend: str
    given_up: list[_GivenUp]


def _file_locks() -> Any:  # noqa: ANN401 - a module that only some systems have
    try:
        return importlib.import_module("fcntl")
    except ImportError as error:
        raise UsageError(
            "This system has no file locks the agent can use; run it on Linux or macOS."
        ) from error


@contextmanager
def only_run(path: Path) -> Iterator[None]:
    """Hold the lock beside the state file. It ends with the process, even a killed one."""
    locks = _file_locks()
    try:
        # Never deleted or replaced: a lock is on the file, not on its name.
        lock = os.open(path.with_name(f"{path.name}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except (OSError, ValueError) as error:
        raise UsageError(f"The state file cannot be locked ({type(error).__name__}).") from error
    try:
        try:
            locks.flock(lock, locks.LOCK_EX | locks.LOCK_NB)
        except BlockingIOError as error:
            raise AnotherRunError from error
        except OSError as error:
            raise UsageError(
                f"The state file cannot be locked ({type(error).__name__})."
            ) from error
        yield
    finally:
        os.close(lock)


class State:
    """Why each rewrite was given up at one backend, on disk as soon as it changes."""

    def __init__(self, path: Path, backend: str) -> None:
        """Read the file, or create it on the first run."""
        self._path = path
        self._backend = backend
        self._given_up: dict[int, DeclineReason] = {}
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            try:
                self._write(self._given_up)
            except OSError as error:
                raise _unusable("written", error) from error
            return
        except (OSError, ValueError) as error:
            raise _unusable("read", error) from error
        try:
            saved = _Saved.model_validate_json(text)
        except ValidationError as error:
            raise UsageError(f"The state file is wrong:{listed_rules(error)}") from error
        if saved.backend != backend:
            raise UsageError("The state file belongs to another backend. Name another file.")
        if not (os.access(path, os.W_OK) and os.access(path.parent, os.W_OK | os.X_OK)):
            raise UsageError("The state file cannot be written.")
        self._given_up = {it.id: it.reason for it in saved.given_up}

    def given_up(self, rewrite_id: int) -> DeclineReason | None:
        return self._given_up.get(rewrite_id)

    def give_up(self, rewrite_id: int, reason: DeclineReason) -> None:
        self._change({**self._given_up, rewrite_id: reason})

    def forget_all_but(self, open_ids: Collection[int]) -> None:
        self._change({it: why for it, why in self._given_up.items() if it in open_ids})

    def _change(self, given_up: dict[int, DeclineReason]) -> None:
        if given_up == self._given_up:
            return
        try:
            self._write(given_up)
        except OSError as error:
            raise RunError(
                f"The state file could not be written ({type(error).__name__})."
            ) from error
        self._given_up = given_up

    def _write(self, given_up: dict[int, DeclineReason]) -> None:
        listed = [{"id": it, "reason": given_up[it]} for it in sorted(given_up)]
        saved = _Saved.model_validate({"backend": self._backend, "givenUp": listed})
        with written_beside(self._path, saved.model_dump_json(by_alias=True) + "\n") as finished:
            finished.replace(self._path)


def _unusable(done: str, error: Exception) -> UsageError:
    return UsageError(f"The state file cannot be {done} ({type(error).__name__}).")
