"""Looks at text the way a reader sees it."""

import unicodedata

LONGEST_QUOTE = 200


def quote(value: object) -> str:
    """Show text from outside on one line, with control characters escaped."""
    shown = repr(value)
    return shown if len(shown) <= LONGEST_QUOTE else f"{shown[:LONGEST_QUOTE]}…"


def readable(text: str) -> str:
    """The text without invisible characters, and with its accents in one form."""
    seen = "".join(character for character in text if unicodedata.category(character) != "Cf")
    return unicodedata.normalize("NFC", seen)


def not_blank(value: str) -> str:
    """A rule for a schema: something can be seen in the text."""
    if not readable(value).strip():
        raise ValueError("must not be blank")
    return value
