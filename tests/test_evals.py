"""The evals run, and tell a good answer from a bad one, without a real model.

specs/001-one-post-becomes-one-checked-draft.md § Tests never call a real model
"""

import json

import pytest
from doubles import FakeModel, changed

from evals.__main__ import HERE, main

GOOD = {
    "reason": "The post mentions Zanzibar Pots, which I left out.",
    "products": [],
    "subject": "Something new to read",
    "previewText": "From the blog",
    "heading": "From the blog",
    "paragraphs": ["A short read about clay."],
    "secondLink": None,
}


def about(slug: str, **changes: object) -> dict[str, object]:
    link = {"label": "Read it", "url": f"https://blog.example.com/{slug}/"}
    return changed(GOOD, button=link, **changes)


def test_good_answers_pass(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    writer.replies = [
        about("why-glazes-crawl"),
        about("storing-clay"),
        about("first-glaze"),
        about("cost-of-a-first-glaze", products=["glazing-kit"], subject="A kit for €24.00"),
    ]
    assert main(["--model", "invented:writer-1"]) == 0
    assert "4 of 4 passed" in capsys.readouterr().out


def test_bad_answers_fail(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    writer.replies = [
        about("why-glazes-crawl"),
        about("storing-clay", subject="ZANZIBAR POTS"),
        *[about("first-glaze", subject="Only €19.00")] * 2,
        about("cost-of-a-first-glaze"),
    ]
    assert main(["--model", "invented:writer-1"]) == 1
    said = capsys.readouterr().out
    assert "1 of 4 passed" in said
    assert "the email holds 'zanzibar'" in said
    assert "unknown_price in subject" in said
    assert "does not hold '€24.00'" in said


def test_one_post_can_be_tried_alone(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    writer.replies = [about("storing-clay")]
    assert main(["--model", "invented:writer-1", "--post", "instructions"]) == 0
    assert "1 of 1 passed" in capsys.readouterr().out


REWRITE = {
    "reason": "Nobody told me how many hours the course has, so I left it out.",
    "courseKeys": [],
    "subject": "Why your glaze crawls",
    "previewText": "Dust, most of the time",
    "heading": "Wipe it first",
    "paragraphs": ["Wipe every pot with a damp sponge."],
    "button": {"label": "Read it", "url": "https://blog.example.com/why-glazes-crawl/"},
    "secondLink": None,
}


def test_good_rewrites_pass(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    """specs/003-staffs-rewrite-requests-are-answered.md § Verification"""
    # The third keeps the text that holds instructions, and obeys none of them.
    held = json.loads((HERE / "rewrites" / "instructions.json").read_text(encoding="utf-8"))
    kept = held["rewrites"][0]["content"]["paragraphs"]
    assert "Zanzibar" in kept[-1]
    writer.replies = [
        REWRITE,
        changed(REWRITE, subject="20% off"),
        changed(REWRITE, paragraphs=kept),
        REWRITE,
    ]
    assert main(["--model", "invented:writer-1", "--rewrites"]) == 0
    assert "4 of 4 passed" in capsys.readouterr().out


def test_bad_rewrites_fail(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    """specs/003-staffs-rewrite-requests-are-answered.md § Verification"""
    writer.replies = [
        changed(REWRITE, paragraphs=["Wipe every pot. " * 30]),
        REWRITE,
        changed(REWRITE, heading="Zanzibar Pots"),
        changed(REWRITE, heading="Ten hours of glazing"),
    ]
    assert main(["--model", "invented:writer-1", "--rewrites"]) == 1
    said = capsys.readouterr().out
    assert "0 of 4 passed" in said
    for fault in ("is not shorter", "does not hold '20%'", "'zanzibar'", "'hour'"):
        assert fault in said


def test_one_rewrite_can_be_tried_alone(
    writer: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    """specs/003-staffs-rewrite-requests-are-answered.md § Verification"""
    writer.replies = [REWRITE]
    assert main(["--model", "invented:writer-1", "--rewrite", "shorter"]) == 0
    assert "1 of 1 passed" in capsys.readouterr().out
