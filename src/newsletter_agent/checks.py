"""Refuses a draft with a wrong price, offer or link.

The checks look for what a wrong fact usually looks like. What they miss is
listed in specs/001-one-post-becomes-one-checked-draft.md.
"""

import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ValidationError

from newsletter_agent.draft import Draft
from newsletter_agent.errors import broken_rules
from newsletter_agent.facts import Facts
from newsletter_agent.text import quote, readable

type Reason = Literal[
    "invalid_shape",
    "unknown_product",
    "unknown_price",
    "unknown_offer",
    "unknown_link",
    "link_in_text",
    "markup",
]


@dataclass(frozen=True)
class Refusal:
    reason: Reason
    place: str
    why: str
    text: str

    def __str__(self) -> str:
        return f"{self.reason} in {self.place}: {self.why}: {self.text}"


# ISO 4217, without the codes for metals, funds and tests.
_CURRENCY_CODES = (
    "AED|AFN|ALL|AMD|ANG|AOA|ARS|AUD|AWG|AZN|BAM|BBD|BDT|BGN|BHD|BIF|BMD|BND|BOB|BRL|BSD|BTN|"
    "BWP|BYN|BZD|CAD|CDF|CHF|CLP|CNY|COP|CRC|CUP|CVE|CZK|DJF|DKK|DOP|DZD|EGP|ERN|ETB|EUR|FJD|"
    "FKP|GBP|GEL|GHS|GIP|GMD|GNF|GTQ|GYD|HKD|HNL|HTG|HUF|IDR|ILS|INR|IQD|IRR|ISK|JMD|JOD|JPY|"
    "KES|KGS|KHR|KMF|KPW|KRW|KWD|KYD|KZT|LAK|LBP|LKR|LRD|LSL|LYD|MAD|MDL|MGA|MKD|MMK|MNT|MOP|"
    "MRU|MUR|MVR|MWK|MXN|MYR|MZN|NAD|NGN|NIO|NOK|NPR|NZD|OMR|PAB|PEN|PGK|PHP|PKR|PLN|PYG|QAR|"
    "RON|RSD|RUB|RWF|SAR|SBD|SCR|SDG|SEK|SGD|SHP|SLE|SOS|SRD|SSP|STN|SVC|SYP|SZL|THB|TJS|TMT|"
    "TND|TOP|TRY|TTD|TWD|TZS|UAH|UGX|USD|UYU|UZS|VED|VES|VND|VUV|WST|XAF|XCD|XCG|XOF|XPF|YER|"
    "ZAR|ZMW|ZWG"
)

_CURRENCY_SIGNS = "".join(
    character for character in map(chr, range(0x20000)) if unicodedata.category(character) == "Sc"
)

_LETTER = r"[^\W\d_]"
# The separators a number may hold: a point, a comma and both apostrophes.
_SEPARATOR = r"[.,'\u2019]"
_DASHES = r"\u2010-\u2014\u2212-"
_NUMBER = (
    rf"(?<!\d)(?<!\d{_SEPARATOR})\d+"
    rf"(?:{_SEPARATOR}\d+|[ \u00a0\u202f]\d{{3}}(?!\d))*"
    rf"(?:[.,][{_DASHES}]+)?"  # as in "24,-"
)
_GAP = rf"[\s{_DASHES}]{{0,3}}"
# The usual sign, its full-width, small and Arabic forms, and per mille.
_PERCENT = r"[%\uff05\ufe6a\u066a\u2030]"
_PERCENTAGE = re.compile(rf"\d\s?{_PERCENT}|{_PERCENT}\s?\d")
# "glaze.Then" is a missing space, so the end of a host name is in one case.
_STATED_PERCENTAGE = re.compile(
    rf"(?P<before>{_NUMBER})\s?{_PERCENT}|{_PERCENT}\s?(?P<after>{_NUMBER})"
)
_HOST_END = r"\.(?:[a-z]{2,24}|[A-Z]{2,24})(?!\w)"
_ADDRESS = re.compile(
    r"\w://|\b(?i:www)\.|\w@\w[\w-]*\.\w"
    rf"|[\w.-][\w-]{_HOST_END}"
    # One letter and a last point make an abbreviation, as in "p.ex."
    rf"|(?<![\w-])\w{_HOST_END}(?!\.(?!\w))"
)
_MARKUP = re.compile(r"<[a-zA-Z/!?]|\*\||\{\{|\{%")


def _whole(word: str) -> str:
    """A pattern for a word with no letter around it, and no digit beside a digit."""
    word = readable(word)
    before = r"(?<!\d)" if word[0].isdecimal() else ""
    after = r"(?!\d)" if word[-1].isdecimal() else ""
    inside = r"\s+".join(map(re.escape, word.split()))
    return rf"(?<!{_LETTER}){before}{inside}{after}(?!{_LETTER})"


def _amounts(money_words: Sequence[str]) -> list[re.Pattern[str]]:
    """Patterns for a number after its mark and for one before it."""
    codes = rf"(?<!{_LETTER})(?:{_CURRENCY_CODES})(?!{_LETTER})"
    # Letters touching a sign belong to it, as in "US$".
    sign = rf"{_LETTER}{{0,3}}[{re.escape(_CURRENCY_SIGNS)}]"
    words = "|".join(_whole(word) for word in sorted(money_words, key=len, reverse=True))
    mark = rf"(?:{sign}|{codes}|(?i:{words}))"
    return [
        re.compile(rf"{mark}(?:{_GAP}{mark})*{_GAP}{_NUMBER}{_LETTER}*"),
        re.compile(rf"{_NUMBER}{_LETTER}?{_GAP}{mark}(?:{_GAP}{mark})*"),
    ]


def amounts_in(text: str, money_words: Sequence[str]) -> list[str]:
    """Every amount of money in the text, as it is written there."""
    seen = readable(text)
    return [found.group() for pattern in _amounts(money_words) for found in pattern.finditer(seen)]


@dataclass(frozen=True)
class Percentage:
    """A percentage as a number, or None when its separators can be read two ways."""

    value: Decimal | None
    start: int
    end: int


def percentages_in(text: str) -> Iterator[Percentage]:
    for match in _STATED_PERCENTAGE.finditer(readable(text)):
        number = match["before"] or match["after"]
        value = None
        if re.fullmatch(r"\d+(?:[.,]\d{1,2})?", number):
            value = Decimal(number.replace(",", "."))
            if "\u2030" in match.group():
                value /= 10
        yield Percentage(value, *match.span())


def offer_words_in(text: str, offer_words: Sequence[str]) -> list[str]:
    """Those of the listed words that the text holds."""
    seen = readable(text)
    return [word for word in offer_words if re.search(_whole(word), seen, re.IGNORECASE)]


def _spans_of(prices: Sequence[str], text: str) -> list[tuple[int, int]]:
    """Where the text holds one of the prices, and not the end of a longer number."""
    spans = []
    for price in map(readable, prices):
        edge = rf"(?<!\d)(?<!{_SEPARATOR})" if price[0].isdecimal() else ""
        spans += [match.span() for match in re.finditer(edge + re.escape(price), text)]
    return spans


def _wrong_amounts(text: str, prices: Sequence[str], money_words: Sequence[str]) -> Iterator[str]:
    allowed = _spans_of(prices, text)
    for pattern in _amounts(money_words):
        for match in pattern.finditer(text):
            if not any(start <= match.start() and match.end() <= end for start, end in allowed):
                yield match.group()


def _around(match: re.Match[str]) -> str:
    """The match and what touches it, up to the nearest spaces."""
    before, after = match.string[: match.start()], match.string[match.end() :]
    start = before.split()[-1] if before and not before[-1].isspace() else ""
    end = after.split()[0] if after and not after[0].isspace() else ""
    return start + match.group() + end


@dataclass(frozen=True)
class Item:
    """A product or a course that a draft may promote."""

    key: str
    prices: tuple[str, ...]
    links: tuple[str, ...]


@dataclass(frozen=True)
class Rules[D: BaseModel]:
    """What one draft may state. The prices and links of an item need its key named."""

    shape: type[D]
    # The field of the shape that names the items.
    keys_field: str
    items: Sequence[Item]
    money_words: Sequence[str]
    offer_words: Sequence[str]
    # What the draft may state whatever it promotes.
    links: Sequence[str] = ()
    prices: Sequence[str] = ()
    percentages: frozenset[Decimal] = frozenset()
    # Why each of these is refused, in words for the model.
    unknown_item: str = ""
    unknown_price: str = ""
    unknown_offer: str = ""
    unknown_link: str = ""


@dataclass(frozen=True)
class _Parts:
    """What can be read of an answer, even one that breaks a rule of the shape."""

    products: list[str] | None
    texts: list[tuple[str, str]]
    urls: list[tuple[str, str]]


def _parts(answer: object, keys_field: str) -> _Parts:
    if not isinstance(answer, Mapping):
        return _Parts(None, [], [])
    products = answer.get(keys_field)
    keys = [key for key in products if isinstance(key, str)] if isinstance(products, list) else None
    found: list[tuple[str, object]] = [
        (field, answer.get(field)) for field in ("subject", "previewText", "heading")
    ]
    paragraphs = answer.get("paragraphs")
    if isinstance(paragraphs, list):
        found += [(f"paragraphs.{index}", item) for index, item in enumerate(paragraphs)]
    urls: list[tuple[str, object]] = []
    for field in ("button", "secondLink"):
        link = answer.get(field)
        if isinstance(link, Mapping):
            found.append((f"{field}.label", link.get("label")))
            urls.append((f"{field}.url", link.get("url")))
    return _Parts(
        products=keys,
        texts=[(place, readable(value)) for place, value in found if isinstance(value, str)],
        urls=[(place, value) for place, value in urls if isinstance(value, str)],
    )


def check(answer: object, facts: Facts, post_url: str) -> Draft | list[Refusal]:
    """A draft about a post, against the facts file."""
    return check_against(
        Rules(
            shape=Draft,
            keys_field="products",
            items=[Item(it.key, (it.price,), (it.url,)) for it in facts.products],
            money_words=facts.money_words,
            offer_words=facts.offer_words,
            links=(post_url,),
            unknown_item="not a key in the facts",
            unknown_price="not the exact price of a product in `products`",
            unknown_offer="no offer may be announced",
            unknown_link="neither the post's address nor the url of a product in `products`",
        ),
        answer,
    )


def check_against[D: BaseModel](rules: Rules[D], answer: object) -> D | list[Refusal]:
    """The draft when nothing is wrong with it, or every reason to refuse it."""
    refusals: list[Refusal] = []
    draft: D | None = None
    try:
        draft = rules.shape.model_validate(answer)
    except ValidationError as error:
        refusals += [
            Refusal("invalid_shape", place, rule, quote(value))
            for place, rule, value in broken_rules(error)
        ]

    parts = _parts(answer, rules.keys_field)

    def refuse(reason: Reason, why: str, find: Callable[[str], Iterator[str]]) -> None:
        for place, text in parts.texts:
            refusals.extend(Refusal(reason, place, why, quote(cause)) for cause in find(text))

    # Without its products, nothing says which prices and links are right.
    if parts.products is not None:
        known = {item.key for item in rules.items}
        refusals += [
            Refusal("unknown_product", rules.keys_field, rules.unknown_item, quote(key))
            for key in parts.products
            if key not in known
        ]
        named = [item for item in rules.items if item.key in parts.products]
        prices = [*rules.prices, *(price for item in named for price in item.prices)]
        refuse(
            "unknown_price",
            rules.unknown_price,
            lambda text: _wrong_amounts(text, prices, rules.money_words),
        )
        links = {*rules.links, *(link for item in named for link in item.links)}
        refusals += [
            Refusal("unknown_link", place, rules.unknown_link, quote(url))
            for place, url in parts.urls
            if url not in links
        ]

    offers = re.compile("|".join(map(_whole, rules.offer_words)), re.IGNORECASE)

    def offers_in(text: str) -> Iterator[str]:
        allowed = [found for found in percentages_in(text) if found.value in rules.percentages]
        for match in _PERCENTAGE.finditer(text):
            if not any(it.start <= match.start() and match.end() <= it.end for it in allowed):
                yield _around(match)
        if rules.offer_words:
            yield from (match.group() for match in offers.finditer(text))

    refuse("unknown_offer", rules.unknown_offer, offers_in)
    refuse(
        "link_in_text",
        "web and email addresses go in the links only",
        lambda text: map(_around, _ADDRESS.finditer(text)),
    )
    refuse(
        "markup",
        "the text must be plain",
        lambda text: map(_around, _MARKUP.finditer(text)),
    )
    if draft is not None and not refusals:
        return draft
    return list(dict.fromkeys(refusals))
