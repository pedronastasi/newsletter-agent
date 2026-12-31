"""Doubles for the blog and the model, and a guard against any other connection."""

import json
import os
import socket
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import rewrite_doubles
from doubles import FACTS, Agent, Blog, FakeModel
from rewrite_doubles import BACKEND, TOKEN, FakeBackend, RewriteAgent

from newsletter_agent import model

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def no_connections(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fail a test that opens a connection, even when the code hides the error."""
    tried: list[str] = []

    def refuse(*arguments: object, **options: object) -> None:
        tried.append(repr(arguments[-1]))
        raise OSError("tests open no connections")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield
    if tried:
        pytest.fail(f"the test opened a connection: {', '.join(tried)}")


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the person who runs the tests has set changes nothing."""
    for name in list(os.environ):
        if name.startswith(("NEWSLETTER_AGENT_", "LANGSMITH_", "LANGCHAIN_")):
            monkeypatch.delenv(name)


@pytest.fixture
def blog(monkeypatch: pytest.MonkeyPatch) -> Blog:
    double = Blog()

    def answer(_: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        return double.answer(request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
    return double


@pytest.fixture
def writer(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    double = FakeModel()
    monkeypatch.setattr(model, "init_chat_model", lambda *_, **__: double)
    return double


@pytest.fixture
def agent(
    blog: Blog, writer: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> Agent:
    facts = tmp_path / "facts-file.json"
    facts.write_text(json.dumps(FACTS), encoding="utf-8")
    return Agent(blog=blog, model=writer, facts=facts, out=tmp_path / "saved-here", capsys=capsys)


@pytest.fixture
def rewrite_agent(
    writer: FakeModel,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> RewriteAgent:
    """The command with one open rewrite, a good model and no state file yet."""
    backend = FakeBackend()

    def answer(_: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        assert request.url.host == httpx.URL(BACKEND).host
        return backend.answer(request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
    monkeypatch.setenv("NEWSLETTER_AGENT_TOKEN", TOKEN)
    writer.replies = [rewrite_doubles.REWRITTEN]
    facts = tmp_path / "facts-file.json"
    facts.write_text(json.dumps(rewrite_doubles.FACTS), encoding="utf-8")
    return RewriteAgent(backend, writer, facts, tmp_path / "rewrites.json", capsys)
