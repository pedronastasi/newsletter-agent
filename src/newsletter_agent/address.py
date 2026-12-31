"""Reads the web addresses the agent accepts."""

import re
from urllib.parse import urlsplit

_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_HOST_NAME = re.compile(rf"{_LABEL}(\.{_LABEL})*")


def is_host_name(value: str) -> bool:
    return len(value) <= 253 and _HOST_NAME.fullmatch(value) is not None


def https_host(url: str) -> str | None:
    """The host of an `https` address with no user name, password or port, or None."""
    if any(character.isspace() or not character.isprintable() for character in url):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    # `netloc` also holds the user name, the password and the port.
    if parts.scheme != "https" or not host or parts.netloc.lower() != host:
        return None
    return host
