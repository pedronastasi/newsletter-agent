"""Reads the web addresses the agent accepts."""

from urllib.parse import urlsplit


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
