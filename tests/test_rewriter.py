"""What a rewrite may state, and what staff's own words add to that.

specs/003-staffs-rewrite-requests-are-answered.md § Verification
"""

import json
from typing import Any

import pytest
from doubles import FakeModel, changed
from rewrite_doubles import (
    COURSES,
    CURRENT,
    FACTS,
    GLAZING,
    POST,
    REQUEST,
    REWRITE,
    REWRITTEN,
    THROWING,
)

from newsletter_agent.checks import check_against
from newsletter_agent.context import read_context
from newsletter_agent.rewrite_facts import PriceFormat, RewriteFacts
from newsletter_agent.rewriter import Rewriter


def reasons(
    draft: dict[str, Any],
    instructions: str = "Make it shorter",
    note: str | None = None,
    post_url: str | None = None,
    **current: Any,  # noqa: ANN401
) -> set[str]:
    """Why the agent refuses the draft, for a rewrite with those words and that text."""
    facts = RewriteFacts.model_validate(FACTS)
    asked = changed(
        REWRITE,
        instructions=instructions,
        request=changed(REQUEST, note=note, postUrl=post_url),
        content=changed(CURRENT, **current),
    )
    context = read_context(
        json.dumps({"rewrites": [asked], "courses": COURSES}).encode(), facts.sites
    )
    rules = Rewriter(FakeModel(), facts).rules(context.rewrites[0], context.courses)
    result = check_against(rules, draft)
    return {refusal.reason for refusal in result} if isinstance(result, list) else set()


def saying(text: str) -> dict[str, Any]:
    return changed(REWRITTEN, paragraphs=[text])


def linking(url: str, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return changed(REWRITTEN, button={"label": "Read it", "url": url}, **changes)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("It costs €1,024.00.", set()),
        ("It costs €1,024.", {"unknown_price"}),
        ("It costs €1024.00.", {"unknown_price"}),
        ("It costs €80.00.", {"unknown_price"}),  # Of a course it does not name.
    ],
)
def test_a_price_is_the_exact_one_of_a_named_course(text: str, expected: set[str]) -> None:
    """(specs/003 V8)"""
    assert reasons(saying(text)) == expected


@pytest.mark.parametrize(
    ("price", "thousands", "decimal", "written"),
    [
        ("1024.00", ",", ".", "€1,024.00"),
        ("1024.00", ".", ",", "€1.024,00"),
        ("1234567.50", " ", ",", "€1 234 567,50"),
        ("1024.00", "", ".", "€1024.00"),
        ("999.00", ",", ".", "€999.00"),
    ],
)
def test_a_price_is_written_in_the_format(
    price: str, thousands: str, decimal: str, written: str
) -> None:
    """(specs/003 V8)"""
    how = PriceFormat.model_validate(
        {"before": "€", "after": "", "thousands": thousands, "decimal": decimal}
    )
    assert how.written(price) == written


@pytest.mark.parametrize(
    "where",
    [
        {"instructions": "Say it is 20 % off until Friday, on sale"},
        {"note": "A sale, 20% off"},
        {"paragraphs": ["Our sale: 20% off."]},
        {"button": {"label": "Sale: 20.0%", "url": POST}},
    ],
)
def test_an_offer_somebody_made_is_accepted(where: dict[str, Any]) -> None:
    """(specs/003 V10)"""
    assert reasons(saying("On sale: 20% off."), **where) == set()
    assert reasons(saying("On sale: % 20 off."), **where) == set()
    assert reasons(saying("It is 25% off."), **where) == {"unknown_offer"}
    assert reasons(saying("It is 120% off."), **where) == {"unknown_offer"}
    assert reasons(saying("It is 20.5% off."), **where) == {"unknown_offer"}
    assert reasons(saying("It is free."), **where) == {"unknown_offer"}


def test_an_offer_in_the_reason_of_the_text_is_nobodys() -> None:
    """Only the reviewer reads `reason`. (specs/003 V10)"""
    assert reasons(saying("20% off."), reason="Not 20% off, as asked") == {"unknown_offer"}


@pytest.mark.parametrize(
    ("instructions", "text", "expected"),
    [
        ("Say it costs €900", "It costs €900.", set()),
        ("Say it costs €900", "It costs €900.00.", set()),
        ("Say it costs 900 euros", "It costs 900 euros.", set()),
        ("Say it costs 900", "It costs €900.00.", set()),
        ("Say it costs 900.", "It costs €900.00.", set()),
        ("Say it costs 1,900.5", "It costs €1,900.50.", set()),
        ("Say it costs 900", "It costs €900.", {"unknown_price"}),
        ("Say it costs 900", "It costs €90.00.", {"unknown_price"}),
        ("Say it costs 1.900", "It costs €1,900.00.", {"unknown_price"}),
        ("Say it is 20% off", "It costs €20.00.", {"unknown_price"}),
        ("Say 20% off and 900", "20% off: €900.00.", set()),
    ],
)
def test_a_price_staff_wrote_is_accepted(instructions: str, text: str, expected: set[str]) -> None:
    """(specs/003 V10)"""
    assert reasons(saying(text), instructions=instructions) == expected
    assert reasons(saying(text), note=instructions) == expected


def test_a_price_of_the_current_text_is_not() -> None:
    """(specs/003 V10)"""
    assert reasons(saying("Now €950.00."), paragraphs=["Now €950.00."]) == {"unknown_price"}


def test_a_space_between_thousands_is_read() -> None:
    """(specs/003 V10)"""
    how = PriceFormat.model_validate(
        {"before": "", "after": " €", "thousands": " ", "decimal": ","}
    )
    assert how.numbers_in("1 900 or 1\u00a0900,5 in 2026, 20 pots") == [
        "1900.00",
        "1900.50",
        "2026.00",
        "20.00",
    ]
    assert how.written("1900.50") == "1 900,50 €"


OTHER = "https://other.example.com/glaze/"
MORE = "https://blog.example.com/more/"


@pytest.mark.parametrize(
    ("draft", "words", "expected"),
    [
        (linking(POST), {}, set()),
        (linking(MORE), {}, {"unknown_link"}),
        (linking(MORE), {"instructions": f"Link to {MORE}."}, set()),
        (linking(MORE), {"instructions": "Link to (blog.example.com/more/)"}, set()),
        (linking(MORE), {"note": f"See {MORE}, please"}, set()),
        (linking(MORE), {"post_url": MORE}, set()),
        (linking(MORE), {"button": {"label": "a", "url": MORE}}, set()),
        (linking(OTHER), {"instructions": f"Link to {OTHER}"}, {"unknown_link"}),
        (linking(OTHER), {"post_url": OTHER}, {"unknown_link"}),
        (linking(OTHER), {"button": {"label": "a", "url": OTHER}}, {"unknown_link"}),
        (linking(GLAZING), {}, set()),
        (linking(THROWING), {}, {"unknown_link"}),
        (linking(THROWING, courseKeys=["throwing"]), {}, set()),
    ],
)
def test_a_link_is_one_that_somebody_gave_on_the_sites(
    draft: dict[str, Any], words: dict[str, Any], expected: set[str]
) -> None:
    """(specs/003 V11)"""
    assert reasons(draft, **words) == expected


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        (changed(REWRITTEN, courseKeys=["weaving"]), {"unknown_product"}),
        (saying("See blog.example.com/more/"), {"link_in_text"}),
        (saying("A <b>thin</b> coat"), {"markup"}),
        (saying("For *|FNAME|*"), {"markup"}),
        (changed(REWRITTEN, courseKeys=["glazing", "glazing"]), {"invalid_shape"}),
        (changed(REWRITTEN, subject="One\nTwo"), {"invalid_shape"}),
        (changed(REWRITTEN, heading="One\tTwo"), {"invalid_shape"}),
        (saying("One\nTwo"), {"invalid_shape"}),
        (changed(REWRITTEN, button={"label": "a\nb", "url": POST}), {"invalid_shape"}),
        (changed(REWRITTEN, subject="Glaze \ud800"), {"invalid_shape"}),
        (changed(REWRITTEN, reason="One\tTwo"), {"invalid_shape"}),
        (changed(REWRITTEN, reason="One\nTwo"), set()),
        (changed(REWRITTEN, products=["glazing"]), {"invalid_shape"}),
    ],
)
def test_the_shape_and_the_other_reasons(draft: dict[str, Any], expected: set[str]) -> None:
    """Even when staff's words hold the address. (specs/003 V12)"""
    assert reasons(draft, instructions="Write blog.example.com/more/ in the text") == expected


@pytest.mark.parametrize(("length", "expected"), [(2000, set()), (2001, {"invalid_shape"})])
def test_an_address_has_a_longest_length(length: int, expected: set[str]) -> None:
    """(specs/003 V12)"""
    long = POST + "a" * (length - len(POST))
    assert reasons(linking(long), post_url=long) == expected
