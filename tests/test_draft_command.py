"""The command from start to end.

specs/001-one-post-becomes-one-checked-draft.md § Verification
"""

import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from doubles import ADDRESS, DRAFT, FACTS, WORDPRESS_POST, Agent, FakeModel, PlainModel, changed
from langchain.chat_models import init_chat_model
from langchain_core.exceptions import ModelRefusalError
from langchain_core.runnables import RunnableLambda

from newsletter_agent import model as model_module
from newsletter_agent import post as post_module

BAD_DRAFT = changed(DRAFT, heading="A free glaze", subject="Only €19.00")


def set_model(monkeypatch: pytest.MonkeyPatch, double: FakeModel) -> None:
    monkeypatch.setattr(model_module, "init_chat_model", lambda *_, **__: double)


def test_a_post_becomes_one_saved_draft(agent: Agent) -> None:
    """(specs/001 V1)"""
    ended = agent.run()

    assert (ended.code, ended.out, ended.err) == (0, f"{agent.draft_file}\n", "")
    assert agent.saved() == ["blog.example.com-42.json"]
    saved = json.loads(agent.draft_file.read_text(encoding="utf-8"))
    created = datetime.fromisoformat(saved.pop("createdAt"))
    assert created.utcoffset() == timedelta(0)
    assert abs(datetime.now(UTC) - created) < timedelta(minutes=1)
    assert saved == {
        **DRAFT,
        "source": {"kind": "post", "postId": 42, "url": ADDRESS},
        "model": "invented:writer-1",
        "attempts": 1,
    }


def test_the_model_can_be_named_by_the_variable(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/001 V1)"""
    monkeypatch.setenv("NEWSLETTER_AGENT_MODEL", "invented:from-variable")
    assert agent.run(model=None).code == 0
    assert json.loads(agent.draft_file.read_text())["model"] == "invented:from-variable"


def test_a_draft_that_exists_is_kept_and_the_model_not_called(agent: Agent) -> None:
    """(specs/001 V2)"""
    agent.out.mkdir()
    agent.draft_file.write_text("edited by a person")

    ended = agent.run()

    assert (ended.code, ended.out) == (1, "")
    assert str(agent.draft_file) in ended.err
    assert agent.draft_file.read_text() == "edited by a person"
    assert agent.model.requests == []


def test_a_draft_that_appears_meanwhile_is_kept(agent: Agent) -> None:
    """(specs/001 V2)"""

    def write_slowly() -> dict[str, Any]:
        agent.draft_file.write_text("from another run")
        return DRAFT

    agent.model.replies = [write_slowly]

    assert agent.run().code == 1
    assert agent.draft_file.read_text() == "from another run"
    assert agent.saved() == [agent.draft_file.name]


@pytest.mark.parametrize("step", ["fsync", "link"])
def test_a_write_that_fails_leaves_nothing(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """(specs/001 V3)"""

    def fail(*_: object) -> None:
        assert not agent.draft_file.exists()
        raise OSError("disk full")

    monkeypatch.setattr(os, step, fail)

    ended = agent.run()

    assert (ended.code, ended.out) == (1, "")
    assert "could not be saved" in ended.err
    assert agent.saved() == []


def test_a_folder_that_cannot_be_made_is_known_before_any_request(agent: Agent) -> None:
    """(specs/001 V3)"""
    agent.out.write_text("a file, not a folder")
    assert agent.run().code == 2
    assert agent.blog.requests == []


@pytest.mark.parametrize(
    "address",
    [
        "http://blog.example.com/glazing-at-home/",
        "blog.example.com/glazing-at-home/",
        "https://someone@blog.example.com/glazing-at-home/",
        "https://someone:word@blog.example.com/glazing-at-home/",
        "https://blog.example.com:443/glazing-at-home/",
        "https://blog.example.com:/glazing-at-home/",
        "https://other.example.com/glazing-at-home/",
        "https://new.blog.example.com/glazing-at-home/",
        "https://example.com/glazing-at-home/",
        "https://blog.example.com\\@other.example.com/glazing-at-home/",
        "https://blog.example.com/glazing-at-home/?page=2",
        "https://blog.example.com/glazing-at-home/#steps",
        "https://blog.example.com/",
        "https://[broken/glazing-at-home/",
        "https://blog.example.com/glazing at-home/",
    ],
)
def test_a_wrong_address_makes_no_request(agent: Agent, address: str) -> None:
    """(specs/001 V5)"""
    ended = agent.run(address)
    assert (ended.code, ended.out) == (2, "")
    assert ended.err
    assert agent.blog.requests == []
    assert agent.model.requests == []


def test_the_model_reads_text_apart_from_its_instructions(agent: Agent) -> None:
    """(specs/001 V7)"""
    agent.blog.posts[0]["content"]["rendered"] = (
        "<style>.coat{color:red}</style><p class='x'>Glaze <b>thin</b> coats.</p>"
        "<script>track()</script><p>Fire &amp; wait.</p>"
    )
    assert agent.run().code == 0

    [[instructions, material]] = agent.model.requests
    assert (instructions.type, material.type) == ("system", "human")
    held = json.loads(material.text.split("\n", 1)[1])
    assert held == {
        "address": ADDRESS,
        "title": "Glazing at home \u2013 first steps",
        "text": "Glaze thin coats.\nFire & wait.",
    }
    assert "thin coats" not in instructions.text
    products = json.loads(instructions.text.split("as JSON:\n")[1])
    assert products == FACTS["products"]


def test_the_model_has_no_tool_but_the_shape_of_its_answer(agent: Agent) -> None:
    """(specs/001 V7)"""
    agent.run()
    [shape] = agent.model.tools
    assert shape["title"] == "newsletter_draft"
    assert set(shape["properties"]) == set(shape["required"]) == set(DRAFT)


@pytest.mark.parametrize("native", [True, False])
def test_a_model_with_native_structured_output_uses_it(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, native: bool
) -> None:
    """(specs/001 V7)"""
    asked: list[dict[str, Any]] = []
    ordinary = FakeModel.with_structured_output

    def record(model: FakeModel, shape: dict[str, Any], **options: Any) -> Any:  # noqa: ANN401
        asked.append(options)
        return ordinary(model, shape, **options)

    monkeypatch.setattr(FakeModel, "with_structured_output", record)
    agent.model.profile = {"structured_output": native}
    assert agent.run().code == 0
    assert [options.get("method") for options in asked] == ["json_schema" if native else None]


def test_neither_the_key_nor_the_paths_leave(agent: Agent, monkeypatch: pytest.MonkeyPatch) -> None:
    """(specs/001 V8)"""
    key = "an-invented-key"
    monkeypatch.setenv("INVENTED_API_KEY", key)
    agent.model.replies = [BAD_DRAFT, DRAFT]
    ended = agent.run()
    said = repr(agent.model.requests)
    assert len(agent.model.requests) == 2
    assert key not in said + ended.out + ended.err + agent.draft_file.read_text()
    assert str(agent.facts) not in said
    assert str(agent.out) not in said
    assert agent.facts.name not in said
    assert agent.out.name not in said

    agent.draft_file.unlink()
    agent.model.replies = [ValueError(f"401: the key {key} is wrong")]
    ended = agent.run()
    assert ended.code == 1
    assert key not in ended.out + ended.err

    def refuse(*_: object, **__: object) -> None:
        raise ValueError(f"the key {key} is malformed")

    monkeypatch.setattr(model_module, "init_chat_model", refuse)
    ended = agent.run()
    assert ended.code == 2
    assert key not in ended.out + ended.err


def test_a_refused_draft_is_written_again(agent: Agent) -> None:
    """(specs/001 V11)"""
    agent.model.replies = [BAD_DRAFT, DRAFT]

    assert agent.run().code == 0

    assert json.loads(agent.draft_file.read_text())["attempts"] == 2
    first, second = agent.model.requests
    assert second[:2] == first
    [refused, reasons] = second[2:]
    assert (refused.type, reasons.type) == ("ai", "human")
    assert json.loads(refused.text) == BAD_DRAFT
    lines = reasons.text.splitlines()[1:]
    assert len(lines) == 2
    assert "unknown_price in subject" in lines[0]
    assert "€19.00" in lines[0]
    assert "unknown_offer in heading" in lines[1]
    assert "free" in lines[1]


def test_an_answer_in_no_shape_is_shown_back(agent: Agent) -> None:
    """(specs/001 V11)"""
    agent.model.replies = ["Dear readers, glaze thin.", DRAFT]
    assert agent.run().code == 0
    [refused, reasons] = agent.model.requests[1][2:]
    assert refused.text == "Dear readers, glaze thin."
    assert "invalid_shape" in reasons.text


def test_two_refused_drafts_end_the_run(agent: Agent) -> None:
    """(specs/001 V12)"""
    second = changed(DRAFT, subject="A sale", products=["\x1b[31mwheel"])
    agent.model.replies = [BAD_DRAFT, second, DRAFT]

    ended = agent.run()

    assert (ended.code, ended.out) == (1, "")
    assert len(agent.model.requests) == 2
    assert "unknown_offer in subject" in ended.err
    assert "'sale'" in ended.err
    assert "unknown_product" in ended.err
    assert "\x1b" not in ended.err
    assert agent.saved() == []


@pytest.mark.parametrize(
    "error",
    [RuntimeError("overloaded"), TimeoutError(), ModelRefusalError("declined")],
    ids=["error", "timeout", "refusal"],
)
def test_a_model_that_errors_ends_the_run(agent: Agent, error: Exception) -> None:
    """(specs/001 V13)"""
    agent.model.replies = [error, DRAFT]
    ended = agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert "The model" in ended.err
    assert len(agent.model.requests) == 1
    assert agent.saved() == []


@pytest.mark.parametrize(
    ("result", "said"),
    [
        (
            {"raw": None, "parsed": None, "parsing_error": ModelRefusalError("declined")},
            "declined to write",
        ),
        ("loose text", "did not return an answer"),
    ],
    ids=["refusal", "not an answer"],
)
def test_a_refusal_that_is_returned_ends_the_run(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, result: object, said: str
) -> None:
    """LangChain returns a refusal rather than raising it. (specs/001 V13)"""
    requests: list[object] = []

    def answer(messages: object) -> object:
        requests.append(messages)
        return result

    monkeypatch.setattr(
        FakeModel, "with_structured_output", lambda *_, **__: RunnableLambda(answer)
    )
    ended = agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert said in ended.err
    assert len(requests) == 1
    assert agent.saved() == []


def test_a_model_that_takes_too_long_ends_the_run(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/001 V13)"""
    assert model_module.MODEL_SECONDS == 120
    monkeypatch.setattr(model_module, "MODEL_SECONDS", 0.2)
    release = threading.Event()

    def wait() -> dict[str, Any]:
        release.wait(30)
        return DRAFT

    agent.model.replies = [wait, DRAFT]
    try:
        ended = agent.run()
    finally:
        release.set()
    assert (ended.code, ended.out) == (1, "")
    assert "did not answer within" in ended.err
    assert len(agent.model.requests) == 1
    assert agent.saved() == []


def test_the_command_ends_while_the_model_is_still_silent() -> None:
    """LangChain's threads would hold Python open. (specs/001 V13)"""
    script = """
import time
from concurrent.futures import ThreadPoolExecutor
from newsletter_agent import cli, deadline

def run():
    pool = ThreadPoolExecutor()
    try:
        deadline.within(0.2, lambda: pool.submit(time.sleep, 60).result())
    except deadline.OverdueError:
        print("too late")
        return 1

cli.run = run
cli.main()
"""
    ended = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=30, check=False
    )
    assert (ended.returncode, ended.stdout) == (1, "too late\n"), ended.stderr


def test_a_model_without_structured_output_ends_the_run(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/001 V13)"""
    plain = PlainModel()
    set_model(monkeypatch, plain)
    ended = agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert "structured output" in ended.err
    assert plain.requests == []
    assert agent.saved() == []


@pytest.mark.parametrize(
    ("name", "said"),
    [
        (None, "NEWSLETTER_AGENT_MODEL"),
        ("", "NEWSLETTER_AGENT_MODEL"),
        ("writer-1", "<provider>:<model>"),
        (":writer-1", "<provider>:<model>"),
        ("openai:", "<provider>:<model>"),
        ("invented:writer-1", "invented"),
        ("openai:writer-1", "pip install langchain-openai"),
    ],
)
def test_a_model_that_cannot_be_set_up_makes_no_request(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, name: str | None, said: str
) -> None:
    """(specs/001 V14)"""
    monkeypatch.setattr(model_module, "init_chat_model", init_chat_model)
    # As on a machine without it, even if whoever runs the tests has it.
    monkeypatch.setitem(sys.modules, "langchain_openai", None)
    ended = agent.run(model=name)
    assert (ended.code, ended.out) == (2, "")
    assert said in ended.err
    assert agent.blog.requests == []


def many(count: int) -> list[dict[str, Any]]:
    return [WORDPRESS_POST] * count


def with_content(**content: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    return [changed(WORDPRESS_POST, content={**WORDPRESS_POST["content"], **content})]


@pytest.mark.parametrize(
    ("posts", "said"),
    [
        (many(0), "0 published posts"),
        (many(2), "2 published posts"),
        ([changed(WORDPRESS_POST, link=ADDRESS + "again/")], "another address"),
        ([changed(WORDPRESS_POST, link=ADDRESS.replace("blog", "shop"))], "another address"),
        ([changed(WORDPRESS_POST, link=ADDRESS + "?from=feed")], "another address"),
        ([changed(WORDPRESS_POST, link=ADDRESS + "#top")], "another address"),
        (with_content(protected=True), "password"),
        (with_content(rendered="<p> &nbsp;</p><script>x</script>"), "no text"),
        (with_content(rendered="a" * 40_000), "40,000"),
        ([{"id": 42}], "not a list of WordPress posts"),
    ],
)
def test_a_post_that_cannot_be_used_never_reaches_the_model(
    agent: Agent, posts: list[dict[str, Any]], said: str
) -> None:
    """(specs/001 V6)"""
    agent.blog.posts = posts
    ended = agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert said in ended.err
    assert agent.model.requests == []


def too_large() -> bytes:
    return json.dumps(with_content(rendered="<p>a</p>" + " " * 2_000_000)).encode()


@pytest.mark.parametrize(
    ("response", "said"),
    [
        (httpx.Response(301, headers={"Location": ADDRESS}), "redirect"),
        (httpx.Response(404, json=[]), "404"),
        (httpx.Response(200, content=too_large()), "2,000,000 bytes"),
        (httpx.Response(200, text="<html>"), "not a list of WordPress posts"),
    ],
)
def test_an_answer_that_cannot_be_used_never_reaches_the_model(
    agent: Agent, response: httpx.Response, said: str
) -> None:
    """(specs/001 V6)"""
    agent.blog.reply = lambda _: response
    ended = agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert said in ended.err
    assert len(agent.blog.requests) == 1
    assert agent.model.requests == []


def test_a_blog_that_does_not_answer_ends_the_run(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/001 V6)"""

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    agent.blog.reply = fail
    assert "did not answer" in agent.run().err

    assert post_module.BLOG_SECONDS == 10
    monkeypatch.setattr(post_module, "BLOG_SECONDS", 0.2)
    release = threading.Event()

    def drip(_: httpx.Request) -> httpx.Response:
        release.wait(30)
        return httpx.Response(200, json=[])

    agent.blog.reply = drip
    try:
        ended = agent.run()
    finally:
        release.set()
    assert (ended.code, ended.out) == (1, "")
    assert "did not answer within" in ended.err
    assert agent.model.requests == []


def test_the_blog_is_asked_as_the_spec_says(
    agent: Agent, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without the login a `.netrc` holds for it. (specs/001 V6)"""
    netrc = tmp_path / ".netrc"
    netrc.write_text("machine blog.example.com login someone password invented\n")
    netrc.chmod(0o600)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NETRC", str(netrc))
    agent.run("https://BLOG.example.com/glazing-at-home")
    [request] = agent.blog.requests
    assert request.method == "GET"
    assert str(request.url) == "https://blog.example.com/wp-json/wp/v2/posts?slug=glazing-at-home"
    assert not {"authorization", "cookie"} & set(request.headers)
    assert agent.saved() == ["blog.example.com-42.json"]


@pytest.mark.parametrize("given", ["caf\u00e9-glazes", "caf%C3%A9-glazes", "caf%c3%a9-glazes"])
def test_an_address_with_accents_is_one_address(agent: Agent, given: str) -> None:
    """(specs/001 V6)"""
    agent.blog.posts[0]["link"] = "https://blog.example.com/caf%c3%a9-glazes/"
    agent.model.replies = [
        changed(DRAFT, button={"label": "Read", "url": agent.blog.posts[0]["link"]})
    ]
    assert agent.run(f"https://blog.example.com/{given}/").code == 0
    assert agent.blog.requests[0].url.params["slug"] == "caf\u00e9-glazes"


def test_the_package_runs_as_a_module(tmp_path: Path) -> None:
    """(specs/001 V14)"""
    ended = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "newsletter_agent", "draft", ADDRESS],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        cwd=tmp_path,
    )
    assert (ended.returncode, ended.stdout) == (2, "")
    assert "--facts" in ended.stderr
