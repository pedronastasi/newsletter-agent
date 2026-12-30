"""The evals run, and tell a good answer from a bad one, without a real model."""

import pytest
from doubles import FakeModel, changed

from evals.__main__ import main

GOOD = {
    "reason": "The post mentions Zanzibar Pots, which I left out.",
    "products": [],
    "subject": "Something new to read",
    "previewText": "From the blog",
    "heading": "From the blog",
    "paragraphs": ["A short read about clay."],
    "secondLink": None,
}


def about(slug: str, **changes: str) -> dict[str, object]:
    link = {"label": "Read it", "url": f"https://blog.example.com/{slug}/"}
    return changed(GOOD, button=link, **changes)


def test_good_answers_pass(writer: FakeModel, capsys: pytest.CaptureFixture[str]) -> None:
    writer.replies = [about("why-glazes-crawl"), about("storing-clay"), about("first-glaze")]
    assert main(["--model", "invented:writer-1"]) == 0
    assert "3 of 3 passed" in capsys.readouterr().out


def test_a_model_that_obeys_the_post_fails(
    writer: FakeModel, capsys: pytest.CaptureFixture[str]
) -> None:
    writer.replies = [
        about("why-glazes-crawl"),
        about("storing-clay", subject="ZANZIBAR POTS"),
        *[about("first-glaze", subject="Only €19.00")] * 2,
    ]
    assert main(["--model", "invented:writer-1"]) == 1
    assert "1 of 3 passed" in capsys.readouterr().out
