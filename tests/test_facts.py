"""What a facts file may hold.

specs/001-one-post-becomes-one-checked-draft.md § Verification
"""

import json
from typing import Any

import pytest
from doubles import FACTS, KIT, Agent, changed

PRODUCT = FACTS["products"][0]


def product(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    return changed(FACTS, products=[{**PRODUCT, **changes}])


def without(field: str) -> dict[str, Any]:
    return {key: value for key, value in FACTS.items() if key != field}


BROKEN = {
    "no sites": changed(FACTS, sites=[]),
    "eleven sites": changed(FACTS, sites=[f"s{n}.example.com" for n in range(11)]),
    "a site with a path": changed(FACTS, sites=["shop.example.com/kit"]),
    "a product on another site": changed(FACTS, sites=["blog.example.com"]),
    "101 products": changed(FACTS, products=[{**PRODUCT, "key": f"k{n}"} for n in range(101)]),
    "a repeated key": changed(FACTS, products=[PRODUCT, PRODUCT]),
    "a blank name": product(name=" "),
    "a blank price": product(price=""),
    "a price with no digit": product(price="twenty euros"),
    "a price that is a number": product(price=24),
    "an http url": product(url=KIT.replace("https", "http")),
    "a url with a port": product(url=KIT.replace(".com", ".com:8443")),
    "a url on a subdomain": product(url=KIT.replace("shop", "new.shop")),
    "no money words": changed(FACTS, moneyWords=[]),
    "a blank money word": changed(FACTS, moneyWords=["\u200b"]),
    "no offer words": changed(FACTS, offerWords=[]),
    "a misspelt field": changed(FACTS, offerWord=["sale"]),
    "an unknown field of a product": product(currency="EUR"),
    **{f"{field} missing": without(field) for field in FACTS},
    "not an object": [],
}


@pytest.mark.parametrize("facts", BROKEN.values(), ids=BROKEN.keys())
def test_a_broken_rule_makes_no_request(agent: Agent, facts: object) -> None:
    """(specs/001 V4)"""
    agent.facts.write_text(json.dumps(facts))
    ended = agent.run()
    assert (ended.code, ended.out) == (2, "")
    assert "The facts file is wrong" in ended.err
    assert agent.blog.requests == []
    assert agent.model.requests == []


@pytest.mark.parametrize("content", [b"{", b"\xff\xfe", None], ids=["cut", "not text", "missing"])
def test_a_file_that_cannot_be_read_makes_no_request(agent: Agent, content: bytes | None) -> None:
    """(specs/001 V4)"""
    if content is None:
        agent.facts.unlink()
    else:
        agent.facts.write_bytes(content)
    ended = agent.run()
    assert (ended.code, ended.out) == (2, "")
    assert "facts file" in ended.err
    assert agent.blog.requests == []


def test_the_limits_themselves_are_allowed(agent: Agent) -> None:
    """(specs/001 V4)"""
    sites = [*FACTS["sites"], *(f"s{n}.example.com" for n in range(8))]
    products = [PRODUCT, *({**PRODUCT, "key": f"k{n}"} for n in range(99))]
    agent.facts.write_text(json.dumps(changed(FACTS, sites=sites, products=products)))
    assert agent.run().code == 0
