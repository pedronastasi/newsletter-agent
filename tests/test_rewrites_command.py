"""The `rewrites` command from start to end.

specs/003-staffs-rewrite-requests-are-answered.md § Verification
"""

import copy
import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from doubles import FakeModel, changed
from langchain.chat_models import init_chat_model
from langchain_core.exceptions import ModelRefusalError
from rewrite_doubles import (
    BACKEND,
    BAD,
    COURSES,
    CURRENT,
    FACTS,
    POST,
    REQUEST,
    REWRITE,
    REWRITTEN,
    TOKEN,
    FakeBackend,
    RewriteAgent,
    error,
    refused,
)

from newsletter_agent import backend as backend_module
from newsletter_agent import model as model_module


def rewrite(rewrite_id: int, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return changed(REWRITE, id=rewrite_id, **changes)


def given_up(rewrite_id: int, reason: str = "checks_refused") -> dict[str, Any]:
    return {"id": rewrite_id, "reason": reason}


def staffs_message(messages: list[Any]) -> dict[str, Any]:
    held: dict[str, Any] = json.loads(messages[2].text.split("\n", 1)[1])
    return held


def prices_shown(messages: list[Any]) -> list[str]:
    courses = json.loads(messages[0].text.split("as JSON:\n")[-1])
    return [product["price"] for course in courses for product in course["products"]]


# V1 and V2


def test_every_open_rewrite_is_answered_oldest_first(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V1)"""
    rewrite_agent.backend.rewrites = [rewrite(7), rewrite(4)]
    link = {"label": "The course", "url": COURSES[0]["products"][0]["url"]}
    rewrite_agent.model.replies = [REWRITTEN, changed(REWRITTEN, secondLink=link)]

    ended = rewrite_agent.run()

    assert (ended.code, ended.out, ended.err) == (0, "4\n7\n", "")
    without = {name: value for name, value in REWRITTEN.items() if name != "secondLink"}
    assert rewrite_agent.backend.submitted == [
        {"source": {"kind": "rewrite", "id": 4}, **without},
        {"source": {"kind": "rewrite", "id": 7}, **without, "secondLink": link},
    ]


def test_with_none_open_the_model_is_not_called(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V1)"""
    rewrite_agent.backend.rewrites = []
    ended = rewrite_agent.run()
    assert (ended.code, ended.out, ended.err) == (0, "", "")
    assert rewrite_agent.model.requests == []


def test_the_backend_and_the_model_can_be_named_by_variables(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/003 V1)"""
    monkeypatch.setenv("NEWSLETTER_AGENT_BACKEND", BACKEND)
    monkeypatch.setenv("NEWSLETTER_AGENT_MODEL", "invented:from-variable")
    ended = rewrite_agent.run(backend=None, model=None)
    assert (ended.code, ended.out) == (0, "4\n")


def test_the_context_is_read_before_each_submission(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V2)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5), rewrite(6)]

    def meanwhile() -> dict[str, Any]:
        backend.close(5)
        backend.courses[0]["products"][0]["price"] = "990.00"
        return REWRITTEN

    rewrite_agent.model.replies = [
        meanwhile,
        changed(REWRITTEN, subject="Now €990.00"),
    ]

    ended = rewrite_agent.run()

    assert (ended.code, ended.out) == (0, "4\n6\n")
    assert "Rewrite 5: dropped" in ended.err
    first, second = rewrite_agent.model.requests
    assert prices_shown(first) == ["€1,024.00", "€80.00"]
    assert prices_shown(second) == ["€990.00", "€80.00"]


# V3


def test_a_second_run_meanwhile_does_nothing(rewrite_agent: RewriteAgent) -> None:
    """Also once the first has replaced the state file. (specs/003 V3)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5)]
    codes: list[tuple[int, int, str]] = []

    def run_again() -> dict[str, Any]:
        before = len(backend.requests)
        ended = rewrite_agent.run()
        codes.append((ended.code, len(backend.requests) - before, ended.out))
        assert "Another run" in ended.err
        return BAD

    rewrite_agent.model.replies = [run_again, BAD, run_again, REWRITTEN]

    assert rewrite_agent.run().code == 0
    assert codes == [(0, 0, "")] * 2
    assert backend.declined == [given_up(4)]
    lock = rewrite_agent.state.with_name("rewrites.json.lock")
    assert lock.read_bytes() == b""


def test_a_run_that_is_killed_blocks_nobody(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V3)"""
    script = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from newsletter_agent.state import only_run\n"
        "with only_run(Path(sys.argv[1])):\n"
        "    print('held', flush=True)\n"
        "    time.sleep(60)\n"
    )
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script, str(rewrite_agent.state)], stdout=subprocess.PIPE, text=True
    ) as other:
        assert other.stdout is not None
        try:
            assert other.stdout.readline() == "held\n"
            assert rewrite_agent.run().code == 0
            assert rewrite_agent.backend.requests == []
        finally:
            other.kill()
    assert rewrite_agent.run().out == "4\n"


# V4


@pytest.mark.parametrize(
    "address",
    [
        None,
        "",
        "http://api.example.com",
        "api.example.com",
        "https://",
        "https://someone@api.example.com",
        "https://someone:word@api.example.com",
        "https://api.example.com:443",
        "https://api.example.com:",
        "https://api.example.com/",
        "https://api.example.com/v1",
        "https://api.example.com?",
        "https://api.example.com?a=b",
        "https://api.example.com#top",
        "https://api..example.com",
        "https://api.example.com ",
    ],
)
def test_a_wrong_backend_makes_no_request(rewrite_agent: RewriteAgent, address: str | None) -> None:
    """(specs/003 V4)"""
    ended = rewrite_agent.run(backend=address)
    assert (ended.code, ended.out) == (2, "")
    assert "backend" in ended.err
    assert "word" not in ended.err
    assert rewrite_agent.backend.requests == []


@pytest.mark.parametrize("option", ["facts", "state"])
def test_an_option_that_is_missing_makes_no_request(
    rewrite_agent: RewriteAgent, option: str
) -> None:
    """(specs/003 V4)"""
    ended = rewrite_agent.run(**{option: None})
    assert ended.code == 2
    assert f"--{option}" in ended.err
    assert rewrite_agent.backend.requests == []


@pytest.mark.parametrize(
    ("name", "said"),
    [
        (None, "NEWSLETTER_AGENT_MODEL"),
        ("writer-1", "<provider>:<model>"),
        ("openai:writer-1", "pip install langchain-openai"),
    ],
)
def test_a_model_that_cannot_be_set_up_makes_no_request(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch, name: str | None, said: str
) -> None:
    """(specs/003 V4)"""
    monkeypatch.setattr(model_module, "init_chat_model", init_chat_model)
    monkeypatch.setitem(sys.modules, "langchain_openai", None)
    ended = rewrite_agent.run(model=name)
    assert ended.code == 2
    assert said in ended.err
    assert rewrite_agent.backend.requests == []


@pytest.mark.parametrize("token", [None, "", TOKEN[1:], TOKEN + "\u00e9", TOKEN + "\nx: y"])
def test_a_wrong_token_makes_no_request(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch, token: str | None
) -> None:
    """(specs/003 V4)"""
    monkeypatch.delenv("NEWSLETTER_AGENT_TOKEN")
    if token is not None:
        monkeypatch.setenv("NEWSLETTER_AGENT_TOKEN", token)
    ended = rewrite_agent.run()
    assert ended.code == 2
    assert "NEWSLETTER_AGENT_TOKEN" in ended.err
    assert not token or token not in ended.err
    assert rewrite_agent.backend.requests == []


def price_format(**changes: str) -> dict[str, Any]:
    return changed(FACTS, priceFormat={**FACTS["priceFormat"], **changes})


@pytest.mark.parametrize(
    "facts",
    [
        changed(FACTS, sites=[]),
        changed(FACTS, sites=["https://blog.example.com"]),
        changed(FACTS, moneyWords=[]),
        changed(FACTS, offerWords=[]),
        changed(FACTS, products=[]),
        {name: value for name, value in FACTS.items() if name != "priceFormat"},
        price_format(before=" ", after="\u200b"),
        price_format(thousands="'"),
        price_format(decimal=""),
        price_format(thousands=".", decimal="."),
        price_format(currency="€"),
    ],
)
def test_wrong_facts_make_no_request(rewrite_agent: RewriteAgent, facts: dict[str, Any]) -> None:
    """(specs/003 V4)"""
    rewrite_agent.facts.write_text(json.dumps(facts))
    ended = rewrite_agent.run()
    assert ended.code == 2
    assert "facts file" in ended.err
    assert rewrite_agent.backend.requests == []


@pytest.mark.parametrize(
    "saved",
    [
        "not JSON",
        "[]",
        json.dumps({"backend": BACKEND}),
        json.dumps({"backend": BACKEND, "givenUp": [4]}),
        json.dumps({"backend": BACKEND, "givenUp": [{"id": 4}]}),
        json.dumps({"backend": BACKEND, "givenUp": [given_up(4, "too_hard")]}),
        json.dumps({"backend": BACKEND, "givenUp": [], "more": 1}),
        json.dumps({"backend": "https://other.example.com", "givenUp": []}),
    ],
)
def test_a_wrong_state_file_makes_no_request(rewrite_agent: RewriteAgent, saved: str) -> None:
    """(specs/003 V4)"""
    rewrite_agent.state.write_text(saved)
    ended = rewrite_agent.run()
    assert ended.code == 2
    assert "state file" in ended.err
    assert rewrite_agent.backend.requests == []
    assert rewrite_agent.state.read_text() == saved


@pytest.mark.parametrize("exists", [True, False])
def test_a_state_file_that_cannot_be_written_makes_no_request(
    rewrite_agent: RewriteAgent, tmp_path: Path, exists: bool
) -> None:
    """(specs/003 V4)"""
    closed = tmp_path / "closed"
    closed.mkdir()
    state = closed / "rewrites.json"
    state.with_name("rewrites.json.lock").touch()
    if exists:
        state.write_text(json.dumps({"backend": BACKEND, "givenUp": []}))
    closed.chmod(0o500)
    try:
        ended = rewrite_agent.run(state=str(state))
        assert rewrite_agent.run(state=str(tmp_path / "no-folder" / "s.json")).code == 2
    finally:
        closed.chmod(0o700)
    assert ended.code == 2
    assert "state file" in ended.err
    assert rewrite_agent.backend.requests == []


# V5 and V6


def test_the_token_goes_to_the_backend_only(rewrite_agent: RewriteAgent, tmp_path: Path) -> None:
    """(specs/003 V5)"""
    rewrite_agent.backend.rewrites = [rewrite(4), rewrite(5)]
    rewrite_agent.backend.answers = [refused()]
    rewrite_agent.model.replies = [REWRITTEN, REWRITTEN, BAD, BAD]
    ended = rewrite_agent.run()
    assert ended.code == 0
    assert rewrite_agent.backend.declined == [given_up(5)]
    for request in rewrite_agent.backend.requests:
        assert request.url.host == "api.example.com"
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert TOKEN not in str(request.url) + request.content.decode()
    files = "".join(file.read_text() for file in tmp_path.iterdir())
    assert TOKEN not in repr(rewrite_agent.model.requests) + ended.out + ended.err + files


@pytest.mark.parametrize("step", ["context", "submission", "decline"])
def test_a_redirect_is_not_followed(rewrite_agent: RewriteAgent, step: str) -> None:
    """(specs/003 V5)"""
    away = httpx.Response(307, headers={"Location": "https://other.example.com/"})
    if step == "context":
        rewrite_agent.backend.contexts = [away]
    elif step == "decline":
        rewrite_agent.model.replies = [BAD, BAD]
        rewrite_agent.backend.decline_answers = [away]
    else:
        rewrite_agent.backend.answers = [away]
    ended = rewrite_agent.run()
    assert ended.code == 1
    assert "307" in ended.err
    # After a decline that failed the run goes on, and reads the context again.
    expected = {"context": 1, "submission": 2, "decline": 3}
    assert len(rewrite_agent.backend.requests) == expected[step]


MARK = "PURPLEHERON"
MARKED = changed(REWRITTEN, subject=f"{MARK} glaze", reason=MARK)
MARKED_BAD = changed(MARKED, heading=f"{MARK} €19.00", **{MARK: MARK})


@pytest.mark.parametrize(
    ("replies", "answers"),
    [
        ([MARKED], []),
        ([MARKED_BAD, MARKED_BAD], []),
        ([f"loose {MARK}", f"loose {MARK}"], []),
        ([changed(MARKED, courseKeys=[MARK]), changed(MARKED, courseKeys=[MARK] * 2)], []),
        ([ModelRefusalError(MARK)], []),
        ([RuntimeError(MARK)], []),
        ([MARKED, MARKED], [refused("unknown_offer"), refused("unknown_offer")]),
        ([MARKED], [error(409, "already_drafted", more=MARK)]),
        ([MARKED], [error(404, "unknown_request", more=MARK)]),
        ([MARKED], [error(400, "invalid_request", more=MARK)]),
        ([MARKED], [error(503, MARK)]),
        ([MARKED], [error(422, "draft_refused", reasons=[MARK])]),
    ],
)
def test_neither_output_holds_any_of_the_email(
    rewrite_agent: RewriteAgent, replies: list[Any], answers: list[httpx.Response]
) -> None:
    """(specs/003 V6)"""
    rewrite_agent.backend.rewrites = [
        rewrite(
            4,
            instructions=f"Say {MARK}",
            content=changed(CURRENT, paragraphs=[MARK]),
            request=changed(REQUEST, note=MARK),
        )
    ]
    rewrite_agent.model.replies = replies
    rewrite_agent.backend.answers = [*answers]
    rewrite_agent.backend.decline_answers = [error(503, MARK, more=MARK)]
    ended = rewrite_agent.run()
    assert ended.out + ended.err
    assert MARK not in ended.out + ended.err + rewrite_agent.state.read_text()
    # A decline that failed is sent again by the next run, which says no more.
    again = rewrite_agent.run()
    assert MARK not in again.out + again.err


# V7


def context(**changes: Any) -> httpx.Response:  # noqa: ANN401
    return httpx.Response(200, json={"rewrites": [REWRITE], "courses": COURSES, **changes})


def with_rewrite(**changes: Any) -> httpx.Response:  # noqa: ANN401
    return context(rewrites=[changed(REWRITE, **changes)])


def with_product(**changes: Any) -> httpx.Response:  # noqa: ANN401
    product = {**COURSES[0]["products"][0], **changes}
    return context(courses=[changed(COURSES[0], products=[product])])


def without_answer(request: httpx.Request | None = None) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


BROKEN_CONTEXTS: dict[str, httpx.Response | Callable[[], httpx.Response]] = {
    "no rewrites": httpx.Response(200, json={"courses": []}),
    "no courses": httpx.Response(200, json={"rewrites": []}),
    "an id that is text": with_rewrite(id="4"),
    "an id of zero": with_rewrite(id=0),
    "no instructions": with_rewrite(instructions=None),
    "no content": with_rewrite(content=None),
    "a content without a subject": with_rewrite(
        content={name: value for name, value in CURRENT.items() if name != "subject"}
    ),
    "a link without an address": with_rewrite(content=changed(CURRENT, button={"label": "a"})),
    "another kind of request": with_rewrite(request=changed(REQUEST, about="idea")),
    "a request without its note": with_rewrite(
        request={name: value for name, value in REQUEST.items() if name != "note"}
    ),
    "a reason with a space": with_rewrite(reasons=["unknown price"]),
    "a reason in capitals": with_rewrite(reasons=["UNKNOWN"]),
    "an empty reason": with_rewrite(reasons=[""]),
    "a reason of 51 characters": with_rewrite(reasons=["a" * 51]),
    "a price without decimals": with_product(price="1024"),
    "a price that is a number": with_product(price=1024.5),
    "a price already written": with_product(price="1,024.00"),
    "a page that is not https": with_product(url="http://shop.example.com/glazing/"),
    "a page on another host": with_product(url="https://other.example.com/glazing/"),
    "a key used twice": context(courses=[COURSES[0], COURSES[0]]),
    "over 2 MB": httpx.Response(200, content=b" " * 2_000_001),
    "not JSON": httpx.Response(200, text="<html>"),
    "an error": httpx.Response(503, json={}),
    "no connection": without_answer,
}


@pytest.mark.parametrize("later", [False, True], ids=["first read", "later read"])
@pytest.mark.parametrize("answer", BROKEN_CONTEXTS.values(), ids=BROKEN_CONTEXTS.keys())
def test_a_broken_context_ends_the_run(
    rewrite_agent: RewriteAgent,
    answer: httpx.Response | Callable[[], httpx.Response],
    later: bool,
) -> None:
    """(specs/003 V7)"""
    backend, model = rewrite_agent.backend, rewrite_agent.model
    backend.rewrites = [rewrite(4), rewrite(5)]
    model.replies = [REWRITTEN, REWRITTEN]
    # One response serves two tests, and is read once.
    given = answer if callable(answer) else copy.copy(answer)
    backend.contexts = [None, given] if later else [given]

    ended = rewrite_agent.run()

    assert (ended.code, ended.out) == (1, "4\n" if later else "")
    assert "backend" in ended.err
    assert len(model.requests) == (1 if later else 0)
    assert ("Rewrite 5: not answered" in ended.err) == later


@pytest.mark.parametrize("step", ["context", "submission"])
def test_a_backend_that_is_silent_ends_the_run(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """(specs/003 V7, V14)"""
    assert backend_module.BACKEND_SECONDS == 60
    monkeypatch.setattr(backend_module, "BACKEND_SECONDS", 0.2)
    release = threading.Event()

    def wait() -> httpx.Response:
        release.wait(30)
        return httpx.Response(500)

    backend = rewrite_agent.backend
    if step == "context":
        backend.contexts = [wait]
    else:
        backend.answers = [wait]
    try:
        ended = rewrite_agent.run()
    finally:
        release.set()
    assert ended.code == 1
    assert "did not answer within" in ended.err
    assert len(rewrite_agent.model.requests) == len(backend.submitted)
    assert len(backend.requests) == (1 if step == "context" else 2)
    assert rewrite_agent.given_up() == []


def test_what_the_agent_does_not_know_is_accepted(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V7)"""
    known = {
        "unknown_price": "amount of money",
        "unknown_offer": "percentage",
        "unknown_link": "sites",
        "link_in_text": "web address",
        "merge_tag": "*|",
    }
    open_one = rewrite(4, reasons=[*known, "too_l0ud"], askedBy="someone")
    rewrite_agent.backend.rewrites = [open_one]
    rewrite_agent.backend.contexts = [
        httpx.Response(200, json={"rewrites": [open_one], "courses": COURSES, "ideaDue": True})
    ]
    assert rewrite_agent.run().code == 0
    told = staffs_message(rewrite_agent.model.requests[0])["anEarlierRewriteWasRefusedBecause"]
    assert len(told) == 6
    for words, line in zip(known.values(), told, strict=False):
        assert words in line
    assert told[-1] == "too_l0ud"


# V8 and V9


def test_a_price_reaches_the_model_as_the_reader_sees_it(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V8)"""
    rewrite_agent.model.replies = [changed(REWRITTEN, subject="Glazing, €1,024.00")]
    assert rewrite_agent.run().out == "4\n"
    assert prices_shown(rewrite_agent.model.requests[0]) == ["€1,024.00", "€80.00"]

    rewrite_agent.backend.rewrites = [rewrite(5)]
    rewrite_agent.facts.write_text(json.dumps(price_format(before="$", thousands=".", decimal=",")))
    rewrite_agent.model.replies = [changed(REWRITTEN, subject="Glazing, $1.024,00")]
    assert rewrite_agent.run().out == "5\n"
    assert prices_shown(rewrite_agent.model.requests[1]) == ["$1.024,00", "$80,00"]


def test_the_first_request_keeps_the_text_apart(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V9)"""
    rewrite_agent.backend.rewrites = [
        rewrite(
            4,
            instructions="Say it costs 900",
            request=changed(REQUEST, note="For beginners", postUrl=POST),
            reasons=["unknown_link"],
        )
    ]
    rewrite_agent.run()

    [[rules, text, staff]] = rewrite_agent.model.requests
    assert [it.type for it in (rules, text, staff)] == ["system", "human", "human"]
    assert json.loads(text.text.split("\n", 1)[1]) == CURRENT
    assert CURRENT["paragraphs"][0] not in rules.text + staff.text
    assert "beginners" not in rules.text + text.text
    held = staffs_message([rules, text, staff])
    assert held["instructions"] == "Say it costs 900"
    assert held["pricesStaffAllow"] == ["€900.00"]
    assert held["originalRequest"] == {
        "id": 9,
        "about": "course",
        "postUrl": POST,
        "courseKey": "glazing",
        "note": "For beginners",
    }
    assert len(held["anEarlierRewriteWasRefusedBecause"]) == 1
    [shape] = rewrite_agent.model.tools
    assert shape["title"] == "newsletter_draft"
    assert set(shape["properties"]) == set(shape["required"]) == set(REWRITTEN)


def test_an_ordinary_request_holds_the_instructions_alone(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V9)"""
    rewrite_agent.run()
    assert staffs_message(rewrite_agent.model.requests[0]) == {"instructions": "Make it shorter"}


# V12 to V15


def test_a_decline_names_each_reason_and_its_field(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V12)"""
    faulty = changed(
        REWRITTEN,
        courseKeys=["weaving"],
        subject="See shop.example.com",
        heading="A <b>glaze</b>",
    )
    rewrite_agent.model.replies = [faulty, faulty]
    ended = rewrite_agent.run()
    assert ended.code == 0
    [line] = ended.err.splitlines()
    assert line.startswith("Rewrite 4: declined")
    for fault in ("unknown_product in courseKeys", "link_in_text in subject", "markup in heading"):
        assert fault in line
    assert rewrite_agent.backend.submitted == []


def test_a_draft_the_agent_refuses_is_not_submitted(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V13)"""
    rewrite_agent.model.replies = [BAD, REWRITTEN]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out, ended.err) == (0, "4\n", "")
    [submitted] = rewrite_agent.backend.submitted
    assert submitted["subject"] == REWRITTEN["subject"]
    first, second = rewrite_agent.model.requests
    assert second[:3] == first
    assert json.loads(second[3].text) == BAD
    assert "unknown_price in subject" in second[4].text


def test_a_first_refusal_is_answered_in_the_same_run(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V13)"""
    rewrite_agent.backend.answers = [refused("unknown_offer", "brand_new")]
    better = changed(REWRITTEN, subject="A better glaze")
    # The most the model is asked: twice for each submission.
    rewrite_agent.model.replies = [BAD, REWRITTEN, BAD, better]

    ended = rewrite_agent.run()

    assert (ended.code, ended.out, ended.err) == (0, "4\n", "")
    assert [it["subject"] for it in rewrite_agent.backend.submitted] == [
        "Glaze at home",
        "A better glaze",
    ]
    requests = rewrite_agent.model.requests
    assert len(requests) == 4
    assert requests[2][:3] == requests[0]
    [text, reasons] = requests[2][3:]
    assert (text.type, reasons.type) == ("ai", "human")
    assert json.loads(text.text)["subject"] == "Glaze at home"
    assert "percentage" in reasons.text
    assert "brand_new" in reasons.text


def test_a_rewrite_taken_back_after_a_refusal_is_dropped(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V13, V14)"""
    rewrite_agent.backend.answers = [refused()]
    rewrite_agent.backend.contexts = [
        None,
        httpx.Response(200, json={"rewrites": [], "courses": []}),
    ]
    rewrite_agent.backend.contexts += [httpx.Response(200, json={"rewrites": [], "courses": []})]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (0, "")
    assert ended.err.startswith("Rewrite 4: dropped")
    assert len(rewrite_agent.model.requests) == 1


@pytest.mark.parametrize("started", [False, True], ids=["in this run", "one in an earlier run"])
@pytest.mark.parametrize("closed", [True, False])
def test_a_second_refusal_is_the_last(
    rewrite_agent: RewriteAgent, started: bool, closed: bool
) -> None:
    """Even if the backend kept the rewrite open. (specs/003 V12, V13)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4, reasons=["unknown_link"] if started else []), rewrite(5)]
    backend.forgets_to_close = not closed
    second = refused("unknown_offer", "merge_tag")
    backend.answers = [*([] if started else [refused()]), second]
    rewrite_agent.model.replies = [REWRITTEN] * 4

    ended = rewrite_agent.run()

    assert (ended.code, ended.out) == (1, "5\n")
    [line] = ended.err.splitlines()
    assert line.startswith("Rewrite 4: not answered")
    assert "unknown_offer, merge_tag" in line
    ids = [it["source"]["id"] for it in backend.submitted]
    assert ids == ([4, 5] if started else [4, 4, 5])
    assert backend.declined == []
    assert rewrite_agent.given_up() == []


@pytest.mark.parametrize(
    ("answer", "code", "said"),
    [
        (error(409, "already_drafted"), 0, "dropped"),
        (error(404, "unknown_request"), 1, "not answered"),
    ],
)
def test_a_rewrite_that_is_gone_does_not_stop_the_next(
    rewrite_agent: RewriteAgent, answer: httpx.Response, code: int, said: str
) -> None:
    """(specs/003 V14)"""
    rewrite_agent.backend.rewrites = [rewrite(4), rewrite(5)]
    rewrite_agent.backend.answers = [answer]
    rewrite_agent.model.replies = [REWRITTEN, REWRITTEN]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (code, "5\n")
    [line] = ended.err.splitlines()
    assert line.startswith(f"Rewrite 4: {said}")
    assert rewrite_agent.given_up() == []


@pytest.mark.parametrize(
    "answer",
    [
        error(401, "unauthorized"),
        error(429, "too_many_requests"),
        error(503, "facts_unavailable"),
        httpx.Response(302, headers={"Location": "https://other.example.com/"}),
        without_answer,
        error(422, "draft_refused"),
        error(422, "draft_refused", reasons=[]),
        error(422, "cannot_process", reasons=["unknown_price"]),
        error(404, "not_found"),
        error(409, "wrong_status"),
        httpx.Response(409, text="<html>"),
        httpx.Response(404, json={"error": "unknown_request"}),
        httpx.Response(200, json={"id": 1}),
    ],
)
def test_any_other_answer_ends_the_run(
    rewrite_agent: RewriteAgent, answer: httpx.Response | Callable[[], httpx.Response]
) -> None:
    """(specs/003 V14)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5)]
    backend.answers = [answer]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (1, "")
    assert len(backend.requests) == 2
    assert "MESSAGE" not in ended.err
    assert "Rewrite 4: not answered" in ended.err
    assert "Rewrite 5: not answered" in ended.err
    assert backend.declined == []
    assert rewrite_agent.given_up() == []


GIVEN_UP = pytest.mark.parametrize(
    ("replies", "answers", "reason", "code"),
    [
        ([BAD, BAD], [], "checks_refused", 0),
        ([ModelRefusalError("declined")], [], "model_declined", 0),
        ([REWRITTEN], [error(400, "invalid_request")], "submission_invalid", 1),
        ([REWRITTEN], [httpx.Response(400)], "submission_invalid", 1),
        ([REWRITTEN, BAD, BAD], [refused()], "checks_refused", 0),
    ],
    ids=["refused twice", "declined", "a 400", "a 400 without a body", "after a first 422"],
)


@GIVEN_UP
def test_a_rewrite_that_cannot_be_written_is_declined(
    rewrite_agent: RewriteAgent,
    replies: list[Any],
    answers: list[httpx.Response],
    reason: str,
    code: int,
) -> None:
    """(specs/003 V14, V15)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5)]
    backend.answers = [*answers]
    rewrite_agent.model.replies = [*replies, REWRITTEN]

    ended = rewrite_agent.run()

    assert (ended.code, ended.out) == (code, "5\n")
    [line] = ended.err.splitlines()
    assert line.startswith("Rewrite 4: declined")
    assert backend.declined == [{"id": 4, "reason": reason}]
    assert rewrite_agent.given_up() == []


@GIVEN_UP
def test_a_decline_that_failed_is_sent_again_without_the_model(
    rewrite_agent: RewriteAgent,
    replies: list[Any],
    answers: list[httpx.Response],
    reason: str,
    code: int,
) -> None:
    """(specs/003 V15, V16)"""
    backend = rewrite_agent.backend
    backend.answers = [*answers]
    backend.decline_answers = [error(503, "unavailable")] * 2
    rewrite_agent.model.replies = [*replies]
    for _ in range(2):
        ended = rewrite_agent.run()
        assert (ended.code, ended.out) == (1, "")
        [line] = ended.err.splitlines()
        assert line.startswith("Rewrite 4: not declined")
        assert "503" in line
        assert rewrite_agent.given_up() == [given_up(4, reason)]
    asked = len(rewrite_agent.model.requests)

    again = rewrite_agent.run()

    assert (again.code, again.out) == (code, "")
    [line] = again.err.splitlines()
    assert line.startswith("Rewrite 4: declined")
    assert reason in line
    assert backend.declined == [{"id": 4, "reason": reason}] * 3
    assert len(rewrite_agent.model.requests) == asked
    assert rewrite_agent.given_up() == []


@pytest.mark.parametrize(
    "answer",
    [
        error(400, "invalid_request"),
        error(401, "invalid_token"),
        error(429, "too_many_requests"),
        error(503, "newsletter_disabled"),
        error(404, "unknown_request"),
        # A backend from before the route.
        httpx.Response(404, json={"message": "Route not found", "error": "Not Found"}),
        error(409, "wrong_status"),
        httpx.Response(409, text="<html>"),
        httpx.Response(302, headers={"Location": "https://other.example.com/"}),
        without_answer,
    ],
)
def test_a_decline_that_fails_does_not_stop_the_next(
    rewrite_agent: RewriteAgent, answer: httpx.Response | Callable[[], httpx.Response]
) -> None:
    """(specs/003 V14)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5)]
    backend.decline_answers = [answer]
    rewrite_agent.model.replies = [BAD, BAD, REWRITTEN]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (1, "5\n")
    [line] = ended.err.splitlines()
    assert line.startswith("Rewrite 4: not declined")
    assert "MESSAGE" not in line
    assert len(backend.declined) == 1
    assert rewrite_agent.given_up() == [given_up(4)]


def test_a_decline_nobody_answers_in_time_does_not_stop_the_next(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/003 V14)"""
    monkeypatch.setattr(backend_module, "BACKEND_SECONDS", 0.5)
    release = threading.Event()

    def wait() -> httpx.Response:
        release.wait(30)
        return httpx.Response(500)

    rewrite_agent.backend.rewrites = [rewrite(4), rewrite(5)]
    rewrite_agent.backend.decline_answers = [wait]
    rewrite_agent.model.replies = [BAD, BAD, REWRITTEN]
    try:
        ended = rewrite_agent.run()
    finally:
        release.set()
    assert (ended.code, ended.out) == (1, "5\n")
    assert "did not answer within" in ended.err
    assert rewrite_agent.given_up() == [given_up(4)]


def test_a_rewrite_closed_before_its_decline_is_dropped(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V14)"""
    backend = rewrite_agent.backend
    backend.rewrites = [rewrite(4), rewrite(5)]

    def taken_back() -> httpx.Response:
        backend.close(4)
        return error(409, "already_drafted")

    backend.decline_answers = [taken_back]
    rewrite_agent.model.replies = [BAD, BAD, REWRITTEN]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (0, "5\n")
    [line] = ended.err.splitlines()
    assert line.startswith("Rewrite 4: dropped")
    assert rewrite_agent.given_up() == []


def test_a_model_that_fails_gives_nothing_up(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(specs/003 V15)"""
    monkeypatch.setattr(model_module, "MODEL_SECONDS", 0.5)
    release = threading.Event()

    def wait() -> dict[str, Any]:
        release.wait(30)
        return REWRITTEN

    rewrite_agent.backend.rewrites = [rewrite(4), rewrite(5), rewrite(6)]
    rewrite_agent.model.replies = [RuntimeError("overloaded"), wait, REWRITTEN]
    try:
        ended = rewrite_agent.run()
    finally:
        release.set()
    assert (ended.code, ended.out) == (1, "6\n")
    first, second = ended.err.splitlines()
    assert first.startswith("Rewrite 4: not answered")
    assert second.startswith("Rewrite 5: not answered")
    assert rewrite_agent.backend.declined == []
    assert rewrite_agent.given_up() == []


# V16


def test_a_missing_state_file_is_created(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V16)"""
    rewrite_agent.backend.rewrites = []
    assert rewrite_agent.run().code == 0
    assert json.loads(rewrite_agent.state.read_text()) == {"backend": BACKEND, "givenUp": []}


def test_a_rewrite_no_longer_open_is_forgotten(rewrite_agent: RewriteAgent) -> None:
    """(specs/003 V16)"""
    saved = {"backend": BACKEND, "givenUp": [given_up(2), given_up(3)]}
    rewrite_agent.state.write_text(json.dumps(saved))
    rewrite_agent.backend.rewrites = [rewrite(3), rewrite(4)]
    rewrite_agent.backend.decline_answers = [error(503, "unavailable")]
    ended = rewrite_agent.run()
    assert (ended.code, ended.out) == (1, "4\n")
    assert rewrite_agent.backend.declined == [given_up(3)]
    assert rewrite_agent.given_up() == [given_up(3)]


def test_a_rewrite_is_in_the_file_when_its_decline_is_sent(rewrite_agent: RewriteAgent) -> None:
    """So a run killed there forgets nothing. (specs/003 V16)"""
    held: list[list[dict[str, Any]]] = []

    def look() -> httpx.Response:
        held.append(rewrite_agent.given_up())
        return httpx.Response(200, json={"id": 1, "status": "in_review"})

    rewrite_agent.backend.decline_answers = [look]
    rewrite_agent.model.replies = [BAD, BAD]
    assert rewrite_agent.run().code == 0
    assert held == [[given_up(4)]]
    assert rewrite_agent.given_up() == []


def test_a_rewrite_given_up_is_never_written_again(rewrite_agent: RewriteAgent) -> None:
    """Even if the backend keeps open what it says is closed. (specs/003 V16)"""
    rewrite_agent.backend.decline_answers = [error(409, "already_drafted")] * 2
    rewrite_agent.model.replies = [BAD, BAD]
    for _ in range(2):
        assert rewrite_agent.run().code == 0
    assert len(rewrite_agent.model.requests) == 2
    assert rewrite_agent.given_up() == [given_up(4)]


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_a_state_write_that_fails_ends_the_run(
    rewrite_agent: RewriteAgent, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """(specs/003 V16)"""
    whole = json.dumps({"backend": BACKEND, "givenUp": []})
    rewrite_agent.state.write_text(whole)
    rewrite_agent.backend.rewrites = [rewrite(4), rewrite(5)]
    rewrite_agent.model.replies = [BAD, BAD, REWRITTEN]

    def fail(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, step, fail)
    ended = rewrite_agent.run()

    assert (ended.code, ended.out) == (1, "")
    assert "could not be written" in ended.err
    assert "Rewrite 4: not declined" in ended.err
    assert rewrite_agent.backend.declined == []
    assert rewrite_agent.state.read_text() == whole
    assert len(rewrite_agent.model.requests) == 2
    left = {file.name for file in rewrite_agent.state.parent.iterdir()}
    assert left == {"facts-file.json", "rewrites.json", "rewrites.json.lock"}


def test_the_doubles_close_a_rewrite_as_the_backend_does() -> None:
    """What the tests above rely on. (specs/003 V13)"""
    backend = FakeBackend()
    for reply in (refused(), refused()):
        assert len(backend.rewrites) == 1
        backend._settle(4, reply)
    assert backend.rewrites == []
    assert FakeModel().replies
