"""An invented shop, its blog and a model that says what a test tells it to."""

import copy
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from pydantic import Field

from newsletter_agent.cli import run

ADDRESS = "https://blog.example.com/glazing-at-home/"
KIT = "https://shop.example.com/glazing-kit/"
CLAY = "https://shop.example.com/clay/"

FACTS: dict[str, Any] = {
    "sites": ["blog.example.com", "shop.example.com"],
    "products": [
        {"key": "glazing-kit", "name": "Glazing Kit", "price": "€24.00", "url": KIT},
        {"key": "clay", "name": "Stoneware Clay", "price": "€9.50", "url": CLAY},
    ],
    "moneyWords": ["euro", "euros"],
    "offerWords": ["discount", "free", "instalments", "sale"],
}

WORDPRESS_POST: dict[str, Any] = {
    "id": 42,
    "link": ADDRESS,
    "status": "publish",
    "title": {"rendered": "Glazing at home &#8211; first steps"},
    "content": {
        "rendered": "<p>Glaze <strong>thin</strong> coats.</p><p>The kit was €19.00.</p>",
        "protected": False,
    },
}

DRAFT: dict[str, Any] = {
    "reason": "Readers ask how to begin.",
    "products": ["glazing-kit"],
    "subject": "Your first glaze",
    "previewText": "Thin coats, and patience",
    "heading": "Glazing at home",
    "paragraphs": ["Two thin coats beat a thick one.", "The Glazing Kit costs €24.00."],
    "button": {"label": "Read the post", "url": ADDRESS},
    "secondLink": {"label": "See the kit", "url": KIT},
}


def changed(original: dict[str, Any], **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return {**copy.deepcopy(original), **changes}


@dataclass
class Blog:
    """Answers with `posts`, unless a test sets another `reply`."""

    posts: list[dict[str, Any]] = field(default_factory=lambda: [copy.deepcopy(WORDPRESS_POST)])
    reply: Callable[[httpx.Request], httpx.Response] | None = None
    requests: list[httpx.Request] = field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.reply(request) if self.reply else httpx.Response(200, json=self.posts)


class FakeModel(BaseChatModel):
    """Gives its `replies` in order through LangChain's own structured output.

    A reply is a draft, loose text, an error to raise, or a function that returns one.
    """

    replies: list[Any] = Field(default_factory=lambda: [copy.deepcopy(DRAFT)])
    requests: list[list[BaseMessage]] = Field(default_factory=list)
    tools: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **options: Any,  # noqa: ANN401
    ) -> Runnable[Any, AIMessage]:
        self.tools = list(tools)
        return self.bind()

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **options: Any,  # noqa: ANN401
    ) -> ChatResult:
        self.requests.append(messages)
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply()
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            message = AIMessage(reply)
        else:
            call = {"name": "newsletter_draft", "args": reply, "id": "call-1"}
            message = AIMessage("", tool_calls=[call])
        return ChatResult(generations=[ChatGeneration(message=message)])


class PlainModel(FakeModel):
    """A model whose package has no structured output."""

    bind_tools = BaseChatModel.bind_tools


@dataclass
class Ended:
    code: int
    out: str
    err: str


@dataclass
class Agent:
    """Runs the command as a person would, against the doubles."""

    blog: Blog
    model: FakeModel
    facts: Path
    out: Path
    capsys: pytest.CaptureFixture[str]

    @property
    def draft_file(self) -> Path:
        return self.out / "blog.example.com-42.json"

    def run(self, address: str = ADDRESS, model: str | None = "invented:writer-1") -> Ended:
        options = ["--facts", str(self.facts), "--out", str(self.out)]
        if model is not None:
            options += ["--model", model]
        code = run(["draft", address, *options])
        printed = self.capsys.readouterr()
        return Ended(code, printed.out, printed.err)

    def saved(self) -> list[str]:
        return [file.name for file in self.out.iterdir()] if self.out.exists() else []
