"""What a draft is refused for.

specs/001-one-post-becomes-one-checked-draft.md § Verification
"""

from typing import Any

import pytest
from doubles import ADDRESS, CLAY, DRAFT, FACTS, KIT, changed

from newsletter_agent.checks import check
from newsletter_agent.draft import Draft
from newsletter_agent.facts import Facts


def reasons(answer: object, facts: dict[str, Any] = FACTS) -> set[str]:
    result = check(answer, Facts.model_validate(facts), ADDRESS)
    return set() if isinstance(result, Draft) else {refusal.reason for refusal in result}


def saying(text: str) -> dict[str, Any]:
    return changed(DRAFT, paragraphs=[text])


def link(**changes: str) -> dict[str, str]:
    return {**DRAFT["button"], **changes}


WITHIN_THE_SHAPE = {
    "the draft of the examples": DRAFT,
    "one character each": changed(
        DRAFT, reason="a", subject="a", previewText="a", heading="a", paragraphs=["a"]
    ),
    "the longest texts": changed(
        DRAFT,
        reason="a" * 500,
        subject="a" * 80,
        previewText="a" * 150,
        heading="a" * 80,
        paragraphs=["a" * 600] * 8,
        button=link(label="a" * 40),
    ),
    "no second link": changed(DRAFT, secondLink=None),
    "no products": changed(DRAFT, products=[], paragraphs=["Glaze."], secondLink=None),
    "three products": changed(DRAFT, products=["glazing-kit", "clay", "clay"]),
    "anything in the reason": changed(DRAFT, reason="<b>Free</b>, €1, 50%, see www.example.com"),
}


@pytest.mark.parametrize("draft", WITHIN_THE_SHAPE.values(), ids=WITHIN_THE_SHAPE.keys())
def test_a_draft_within_the_limits_passes(draft: dict[str, Any]) -> None:
    """(specs/001 V9)"""
    assert reasons(draft) == set()


OUT_OF_SHAPE: dict[str, object] = {
    **{f"{field} missing": {k: v for k, v in DRAFT.items() if k != field} for field in DRAFT},
    **{f"{field} empty": changed(DRAFT, **{field: ""}) for field in ("reason", "subject")},
    **{f"{field} empty": changed(DRAFT, **{field: ""}) for field in ("previewText", "heading")},
    "a blank subject": changed(DRAFT, subject=" \u200b"),
    "a long reason": changed(DRAFT, reason="a" * 501),
    "a long subject": changed(DRAFT, subject="a" * 81),
    "a long preview text": changed(DRAFT, previewText="a" * 151),
    "a long heading": changed(DRAFT, heading="a" * 81),
    "no paragraphs": changed(DRAFT, paragraphs=[]),
    "nine paragraphs": changed(DRAFT, paragraphs=["a"] * 9),
    "an empty paragraph": changed(DRAFT, paragraphs=[""]),
    "a long paragraph": changed(DRAFT, paragraphs=["a" * 601]),
    "an empty label": changed(DRAFT, button=link(label="")),
    "a long label": changed(DRAFT, button=link(label="a" * 41)),
    "a long second label": changed(DRAFT, secondLink=link(label="a" * 41)),
    "four products": changed(DRAFT, products=["glazing-kit"] * 4),
    "products that are not text": changed(DRAFT, products=["glazing-kit", 7]),
    "an unknown field": changed(DRAFT, html="hello"),
    "a field of the agent's": changed(DRAFT, attempts=1),
    "loose text": "Dear readers",
    "nothing": None,
}


@pytest.mark.parametrize("answer", OUT_OF_SHAPE.values(), ids=OUT_OF_SHAPE.keys())
def test_an_answer_out_of_shape_is_refused_for_that_alone(answer: object) -> None:
    """(specs/001 V9)"""
    assert reasons(answer) == {"invalid_shape"}


ONE_FAULT = {
    "unknown_product": [changed(DRAFT, products=["glazing-kit", "wheel"])],
    "unknown_price": [saying("Only €19.00.")],
    "unknown_offer": [
        saying("Now 20% off"),
        saying("Now 20 % off"),
        saying("Now %20 off"),
        saying("A FREE brush"),
        saying("In 3 instalments"),
    ],
    "unknown_link": [
        changed(DRAFT, button=link(url="https://other.example.com/")),
        changed(DRAFT, secondLink=link(url=CLAY)),
        changed(DRAFT, button=link(url="")),
    ],
    "link_in_text": [
        saying("See https://blog.example.com/x"),
        saying("See www.example.com"),
        saying("See shop.example.com/kit."),
        saying("Write to potter@example.com"),
        saying("See x.example"),
        saying("See a.b.example."),
        saying("See kit.pdf"),
    ],
    "markup": [
        saying("Glaze <b>thin</b>"),
        saying("Glaze </p>"),
        saying("<!-- hidden -->"),
        saying("Hello *|FNAME|*"),
        saying("Hello {{ name }}"),
        saying("{% if member %}Hello"),
    ],
}


@pytest.mark.parametrize(
    ("reason", "draft"),
    [(reason, draft) for reason, drafts in ONE_FAULT.items() for draft in drafts],
)
def test_each_fault_has_its_own_reason(reason: str, draft: dict[str, Any]) -> None:
    """(specs/001 V9)"""
    assert reasons(draft) == {reason}


@pytest.mark.parametrize(
    "change",
    [
        {"subject": "A sale"},
        {"previewText": "A sale"},
        {"heading": "A sale"},
        {"paragraphs": ["Glaze.", "A sale"]},
        {"button": link(label="A sale")},
        {"secondLink": link(label="A sale")},
    ],
)
def test_every_text_a_subscriber_reads_is_checked(change: dict[str, Any]) -> None:
    """(specs/001 V9)"""
    assert reasons(changed(DRAFT, **change)) == {"unknown_offer"}


def test_the_reasons_come_together() -> None:
    """(specs/001 V9)"""
    draft = changed(
        DRAFT,
        products=["wheel"],
        subject="a" * 81,
        paragraphs=["A <b>free</b> kit for €1 at www.example.com"],
    )
    assert reasons(draft) == {"invalid_shape", *ONE_FAULT}


@pytest.mark.parametrize(
    "text",
    [
        "Freedom, wholesale and saleable clay",
        "Fire at 1,240 degrees for 8 hours, in 2026",
        "Top 10 glazes, and all 4 to try 3 times",
        "Cones 5 < 6, or {a} and 3 * 4 | 5",
        "Mix one part to three. Then wait",
        "A neuroscientist wrote 24 pages",
        "Any glaze, p.ex. a matt one, a.k.a. a dry one, e.g. ash",
    ],
)
def test_ordinary_text_passes(text: str) -> None:
    """(specs/001 V9)"""
    assert reasons(saying(text)) == set()


@pytest.mark.parametrize(
    "text",
    ["The kit costs €24.00.", "€24.00, or wait", "(€24.00)", "Kit: €24.00\nClay: soon"],
)
def test_the_exact_price_of_a_named_product_passes(text: str) -> None:
    """(specs/001 V10)"""
    assert reasons(saying(text)) == set()


@pytest.mark.parametrize(
    "amount",
    [
        *("€24", "€24.005", "€124.00", "24 euros", "EUR 24"),
        "€9.50",  # of a product the draft does not name
        "€19.00",  # only in the post
        *("€ 24.00", "24.00€", "24.00 €", "€24,00", "€24.00.5", "€1,024.00", "€1 024.00"),
        *("EUR24", "24EUR", "24euros", "24 EUROS", "a 24-euro kit", "euro 24", "€24.00 euros"),
        *("$24.00", "£24", "US$24", "USD $24.00", "24,- €", "2k euros", "24\u00a0€"),
        *("€\u200b19.00", "\u0662\u0664 euros"),
    ],
)
def test_any_other_amount_is_refused(amount: str) -> None:
    """(specs/001 V10)"""
    assert reasons(saying(f"The kit is {amount} today")) == {"unknown_price"}


@pytest.mark.parametrize(
    ("price", "text"),
    [
        ("$24.00", "US$24.00"),
        ("$24.00", "NZD $24.00"),
        ("24.00 €", "124.00 €"),
        ("24.00 €", "1.24.00 €"),
        ("500 €", "1 500 €"),
        ("50 €", ".50 €"),
        ("24", "24 €"),
        ("€24.00 a month", "€24.00"),
    ],
)
def test_a_price_does_not_excuse_an_amount_around_it(price: str, text: str) -> None:
    """(specs/001 V10)"""
    facts = changed(FACTS, products=[{**FACTS["products"][0], "price": price}])
    assert reasons(saying(f"It costs {text} today"), facts) == {"unknown_price"}
    assert reasons(saying(f"It costs {price} today"), facts) == set()


@pytest.mark.parametrize("url", [ADDRESS, KIT])
def test_a_link_to_the_post_or_a_named_product_passes(url: str) -> None:
    """(specs/001 V10)"""
    assert reasons(changed(DRAFT, button=link(url=url))) == set()


def test_a_link_to_a_product_the_draft_does_not_name_is_refused() -> None:
    """(specs/001 V10)"""
    assert reasons(changed(DRAFT, button=link(url=CLAY))) == {"unknown_link"}
    assert reasons(changed(DRAFT, products=["glazing-kit", "clay"], button=link(url=CLAY))) == set()
