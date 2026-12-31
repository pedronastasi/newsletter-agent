"""What staff's own words let a rewrite state, beyond the prices and pages of courses."""

import re
from collections.abc import Sequence
from decimal import Decimal

from newsletter_agent.address import https_host
from newsletter_agent.checks import amounts_in, offer_words_in, percentages_in
from newsletter_agent.rewrite_facts import RewriteFacts
from newsletter_agent.text import readable

_AROUND_AN_ADDRESS = "\"'\u201c\u201d\u2018\u2019\u00ab\u00bb<>()[]{}.,;:!?"


def prices(words: Sequence[str], facts: RewriteFacts) -> list[str]:
    """Amounts as staff wrote them, and every number that is no percentage as a price."""
    found: list[str] = []
    for text in map(readable, words):
        found += amounts_in(text, facts.money_words)
        # A letter in its place keeps the numbers on each side apart.
        rest = text
        for percentage in reversed(list(percentages_in(text))):
            rest = f"{rest[: percentage.start]} x {rest[percentage.end :]}"
        found += map(facts.price_format.written, facts.price_format.numbers_in(rest))
    return list(dict.fromkeys(found))


def percentages(texts: Sequence[str]) -> frozenset[Decimal]:
    found = (percentage.value for text in texts for percentage in percentages_in(text))
    return frozenset(value for value in found if value is not None)


def offer_words_not_in(texts: Sequence[str], facts: RewriteFacts) -> list[str]:
    """The listed words that remain an offer nobody made."""
    used = {word for text in texts for word in offer_words_in(text, facts.offer_words)}
    return [word for word in facts.offer_words if word not in used]


def addresses(words: Sequence[str]) -> list[str]:
    """Web addresses, also those written without `https://`."""
    found = []
    for piece in " ".join(words).split():
        written = re.search(r"https://\S+", piece)
        address = (written.group() if written else piece).strip(_AROUND_AN_ADDRESS)
        found.append(address if written else f"https://{address}")
    return [address for address in found if https_host(address)]
