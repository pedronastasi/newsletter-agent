"""Saves a draft whole or not at all, and never over another."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from newsletter_agent.draft import SavedDraft
from newsletter_agent.errors import RunError, UsageError


def prepare_folder(folder: Path) -> None:
    """Make the folder before the model is paid to write what goes in it."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise UsageError(f"The --out folder cannot be made ({type(error).__name__}).") from error
    if not os.access(folder, os.W_OK | os.X_OK):
        raise UsageError("The --out folder cannot be written to.")


def refuse_existing(path: Path) -> None:
    if os.path.lexists(path):
        raise RunError(f"There is a draft already: {path}. Move or delete it to have another.")


@contextmanager
def written_beside(path: Path, text: str) -> Iterator[Path]:
    """A finished file next to `path`, to put in its place in one step."""
    unfinished = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with unfinished.open("x", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        yield unfinished
    finally:
        unfinished.unlink(missing_ok=True)


def save(draft: SavedDraft, path: Path) -> None:
    text = draft.model_dump_json(by_alias=True, indent=2) + "\n"
    try:
        with written_beside(path, text) as finished:
            # Unlike a rename, a link fails when the name is taken.
            os.link(finished, path)
    except FileExistsError as error:
        raise RunError(
            f"A draft appeared at {path} meanwhile. It was kept, and this one is lost."
        ) from error
    except OSError as error:
        raise RunError(f"The draft could not be saved ({type(error).__name__}).") from error
