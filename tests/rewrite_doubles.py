"""An invented approval service, and the command that answers it."""

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from doubles import Ended, FakeModel, changed

from newsletter_agent.cli import run

BACKEND = "https://api.example.com"
DRAFTS = f"{BACKEND}/api/newsletter-agent/drafts"
DECLINES = f"{BACKEND}/api/newsletter-agent/declined-rewrites"
TOKEN = "invented-token-of-32-characters."  # noqa: S105 - invented
POST = "https://blog.example.com/glaze/"
GLAZING = "https://shop.example.com/glazing/"
THROWING = "https://shop.example.com/throwing/"

FACTS: dict[str, Any] = {
    "sites": ["blog.example.com", "shop.example.com"],
    "moneyWords": ["euro", "euros"],
    "offerWords": ["discount", "free", "instalments", "sale"],
    "priceFormat": {"before": "€", "after": "", "thousands": ",", "decimal": "."},
}

COURSES: list[dict[str, Any]] = [
    {
        "key": "glazing",
        "name": "Glazing",
        "products": [{"modality": "online", "price": "1024.00", "url": GLAZING}],
    },
    {
        "key": "throwing",
        "name": "Throwing",
        "products": [{"modality": "online", "price": "80.00", "url": THROWING}],
    },
]

CURRENT: dict[str, Any] = {
    "reason": "The post explains the kit",
    "courseKeys": ["glazing"],
    "subject": "Glaze at home",
    "previewText": "What you need to start",
    "heading": "Your first glaze",
    "paragraphs": ["Two thin coats beat a thick one."],
    "button": {"label": "Read it", "url": POST},
}

REWRITE: dict[str, Any] = {
    "id": 4,
    "instructions": "Make it shorter",
    "content": CURRENT,
    "request": None,
    "reasons": [],
}

REQUEST: dict[str, Any] = {
    "id": 9,
    "about": "course",
    "postUrl": None,
    "courseKey": "glazing",
    "note": None,
}

# What a good model answers.
REWRITTEN: dict[str, Any] = {
    "reason": "Shorter, as asked",
    "courseKeys": ["glazing"],
    "subject": "Glaze at home",
    "previewText": "Start today",
    "heading": "Your first glaze",
    "paragraphs": ["Two thin coats."],
    "button": {"label": "Read it", "url": POST},
    "secondLink": None,
}
BAD = changed(REWRITTEN, subject="Only €19.00")


def error(status: int, code: str, **more: object) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": code, "message": "MESSAGE of the backend", **more}}
    )


def refused(*reasons: str) -> httpx.Response:
    return error(422, "draft_refused", reasons=list(reasons or ["unknown_price"]))


@dataclass
class FakeBackend:
    """Accepts what it gets, unless a test queues other answers.

    Like the real one, it closes a rewrite that is accepted, declined or refused twice.
    """

    rewrites: list[dict[str, Any]] = field(default_factory=lambda: [copy.deepcopy(REWRITE)])
    courses: list[dict[str, Any]] = field(default_factory=lambda: copy.deepcopy(COURSES))
    # Taken in order; None is the usual answer.
    contexts: list[Callable[[], httpx.Response] | httpx.Response | None] = field(
        default_factory=list
    )
    answers: list[Callable[[], httpx.Response] | httpx.Response] = field(default_factory=list)
    # The same for declines, answered apart from submissions.
    decline_answers: list[Callable[[], httpx.Response] | httpx.Response] = field(
        default_factory=list
    )
    requests: list[httpx.Request] = field(default_factory=list)
    # Unlike the real one, leaves open what it refused twice.
    forgets_to_close: bool = False

    @property
    def submitted(self) -> list[dict[str, Any]]:
        return self._posted(DRAFTS)

    @property
    def declined(self) -> list[dict[str, Any]]:
        return self._posted(DECLINES)

    def _posted(self, address: str) -> list[dict[str, Any]]:
        return [json.loads(it.content) for it in self.requests if str(it.url) == address]

    def close(self, rewrite_id: int) -> None:
        self.rewrites = [it for it in self.rewrites if it["id"] != rewrite_id]

    def answer(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        if request.method == "GET":
            assert str(request.url) == f"{BACKEND}/api/newsletter-agent/context"
            reply = self.contexts.pop(0) if self.contexts else None
            reply = reply() if callable(reply) else reply
            return reply or httpx.Response(200, json=self.context())
        assert request.method == "POST"
        if str(request.url) == DECLINES:
            return self._decline(json.loads(request.content)["id"])
        assert str(request.url) == DRAFTS
        answer = self.answers.pop(0) if self.answers else httpx.Response(201, json={"id": 1})
        answer = answer() if callable(answer) else answer
        self._settle(json.loads(request.content)["source"]["id"], answer)
        return answer

    def context(self) -> dict[str, Any]:
        return {"rewrites": self.rewrites, "courses": self.courses}

    def _decline(self, rewrite_id: int) -> httpx.Response:
        usual = httpx.Response(200, json={"id": 1, "status": "in_review"})
        answer = self.decline_answers.pop(0) if self.decline_answers else usual
        answer = answer() if callable(answer) else answer
        if answer.status_code == 200:
            self.close(rewrite_id)
        return answer

    def _settle(self, rewrite_id: int, answer: httpx.Response) -> None:
        if answer.status_code in (201, 404, 409):
            self.close(rewrite_id)
        if answer.status_code == 422 and "reasons" in answer.json()["error"]:
            [rewrite] = [it for it in self.rewrites if it["id"] == rewrite_id]
            if rewrite["reasons"] and not self.forgets_to_close:
                self.close(rewrite_id)
            rewrite["reasons"] = answer.json()["error"]["reasons"]


@dataclass
class RewriteAgent:
    """Runs `rewrites` as a timer would, against the doubles."""

    backend: FakeBackend
    model: FakeModel
    facts: Path
    state: Path
    capsys: pytest.CaptureFixture[str]

    def run(self, **changes: str | None) -> Ended:
        """With every option, unless one is changed or, with None, left out."""
        options: dict[str, str | None] = {
            "backend": BACKEND,
            "facts": str(self.facts),
            "state": str(self.state),
            "model": "invented:writer-1",
            **changes,
        }
        given = [
            word for name, it in options.items() if it is not None for word in (f"--{name}", it)
        ]
        self.capsys.readouterr()
        try:
            code = run(["rewrites", *given])
        except SystemExit as left:  # argparse, for an option that is missing
            code = int(left.code or 0)
        printed = self.capsys.readouterr()
        return Ended(code, printed.out, printed.err)

    def given_up(self) -> list[dict[str, Any]]:
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        assert saved["backend"] == BACKEND
        held: list[dict[str, Any]] = saved["givenUp"]
        return held
