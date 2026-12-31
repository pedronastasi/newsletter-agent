"""Talks to the approval service, and to nothing else.

Submitting is not sending (C2): no request here approves, schedules or sends.
"""

from dataclasses import dataclass
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from newsletter_agent.address import https_host, is_host_name
from newsletter_agent.deadline import OverdueError, within
from newsletter_agent.errors import RunError, UsageError

BACKEND_VARIABLE = "NEWSLETTER_AGENT_BACKEND"
TOKEN_VARIABLE = "NEWSLETTER_AGENT_TOKEN"  # noqa: S105 - a name, not a token
BACKEND_SECONDS = 60.0
LARGEST_ANSWER = 2_000_000
SHORTEST_TOKEN = 32

# Why the backend refused a draft. It may add a code, which is still a refusal.
type Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,50}$")]


class _Answered(BaseModel):
    """What the agent uses of an answer, which may hold more."""

    model_config = ConfigDict(strict=True)


class _Fault(_Answered):
    code: str
    message: str


class _RefusedDraft(_Answered):
    code: Literal["draft_refused"]
    message: str
    reasons: list[Code] = Field(min_length=1)


class _FaultBody(_Answered):
    error: _Fault


class _RefusedDraftBody(_Answered):
    error: _RefusedDraft


@dataclass(frozen=True)
class Submitted:
    """What became of a submission. Any other answer is an error."""

    outcome: Literal["accepted", "refused", "already_drafted", "malformed", "unknown_request"]
    reasons: tuple[str, ...] = ()


class Backend:
    """One connection, whatever kind of draft it carries."""

    def __init__(self, address: str | None, token: str | None) -> None:
        self.address = _checked_address(address)
        self._token = _checked_token(token)

    def context(self) -> bytes:
        """The work there is and the facts for it, as JSON nobody has checked yet."""
        status, body = self._ask("GET", "/api/newsletter-agent/context")
        if status != httpx.codes.OK:
            raise RunError(f"The backend answered the context with the status {status}.")
        return body

    def submit(self, source: dict[str, Any], content: dict[str, Any]) -> Submitted:
        """Hand in one draft. It is never sent twice: the first may have arrived."""
        status, body = self._ask(
            "POST", "/api/newsletter-agent/drafts", {"source": source, **content}
        )
        if status == httpx.codes.CREATED:
            return Submitted("accepted")
        if status == httpx.codes.BAD_REQUEST:
            return Submitted("malformed")
        try:
            if status == httpx.codes.UNPROCESSABLE_ENTITY:
                refused = _RefusedDraftBody.model_validate_json(body).error
                return Submitted("refused", tuple(refused.reasons))
            if status in (httpx.codes.NOT_FOUND, httpx.codes.CONFLICT):
                code = _FaultBody.model_validate_json(body).error.code
                if status == httpx.codes.NOT_FOUND and code == "unknown_request":
                    return Submitted("unknown_request")
                if status == httpx.codes.CONFLICT and code == "already_drafted":
                    return Submitted("already_drafted")
        except ValidationError:
            pass  # An answer nobody described, like any other status.
        raise RunError(f"The backend answered the submission with the status {status}.")

    def _ask(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, bytes]:
        try:
            return within(BACKEND_SECONDS, lambda: self._send(method, path, body))
        except OverdueError as error:
            raise RunError(
                f"The backend did not answer within {BACKEND_SECONDS:g} seconds."
            ) from error
        except httpx.HTTPError as error:
            raise RunError(f"The backend did not answer ({type(error).__name__}).") from error

    def _send(self, method: str, path: str, body: dict[str, Any] | None) -> tuple[int, bytes]:
        # A redirect could take the token to another host, so none is followed.
        with (
            httpx.Client(follow_redirects=False, timeout=BACKEND_SECONDS) as client,
            client.stream(
                method,
                self.address + path,
                json=body,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self._token}",
                    "User-Agent": "newsletter-agent",
                },
            ) as response,
        ):
            if response.status_code in (httpx.codes.CREATED, httpx.codes.BAD_REQUEST):
                return response.status_code, b""  # The status alone is enough.
            held = bytearray()
            for chunk in response.iter_bytes():
                held += chunk
                if len(held) > LARGEST_ANSWER:
                    raise RunError(f"The backend's answer is over {LARGEST_ANSWER:,} bytes.")
            return response.status_code, bytes(held)


def _checked_address(address: str | None) -> str:
    if not address:
        raise UsageError(f"Give the backend's address with --backend or {BACKEND_VARIABLE}.")
    host = https_host(address)
    # The address is not repeated: a wrong one may hold a password.
    if host is None or not is_host_name(host) or address.lower() != f"https://{host}":
        raise UsageError("The backend's address must be https:// and a host, with nothing else.")
    return f"https://{host}"


def _checked_token(token: str | None) -> str:
    if not token:
        raise UsageError(f"Put the backend's token in {TOKEN_VARIABLE}.")
    # Anything else cannot go in a header.
    if len(token) < SHORTEST_TOKEN or not all("!" <= character <= "~" for character in token):
        raise UsageError(
            f"The token in {TOKEN_VARIABLE} must have at least {SHORTEST_TOKEN} characters: "
            "letters without accents, digits and signs, with no spaces."
        )
    return token
