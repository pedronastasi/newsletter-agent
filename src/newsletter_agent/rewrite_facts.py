"""The facts file of `rewrites`: no products, since the backend has today's prices."""

import re
from decimal import Decimal
from typing import Literal, Self

from pydantic import model_validator

from newsletter_agent.facts import Sites, Strict, WordList
from newsletter_agent.text import readable

# The spaces that separate thousands, as in "1 024".
_SPACES = "[ \u00a0\u202f]"


class PriceFormat(Strict):
    """How a price is written for a reader."""

    before: str
    after: str
    thousands: Literal[".", ",", " ", ""]
    decimal: Literal[".", ","]

    @model_validator(mode="after")
    def _can_be_told_apart(self) -> Self:
        if self.thousands == self.decimal:
            raise ValueError("`thousands` and `decimal` must be different")
        if not readable(self.before + self.after).strip():
            raise ValueError("`before` or `after` must not be blank")
        return self

    def written(self, price: str) -> str:
        """`1024.00`, as the backend sends it, for a reader."""
        whole, _, cents = price.partition(".")
        grouped = re.sub(r"(?<=\d)(?=(?:\d{3})+$)", self.thousands, whole)
        return f"{self.before}{grouped}{self.decimal}{cents}{self.after}"

    def numbers_in(self, text: str) -> list[str]:
        """The numbers of the text that these separators can read, each as `1024.00`."""
        group = {" ": _SPACES, "": None}.get(self.thousands, re.escape(self.thousands))
        plain = r"\d+(?:[.,'\u2019]\d+)*"
        spaced = rf"\d{{1,3}}(?:{_SPACES}\d{{3}}(?!\d))+(?:[.,]\d+)?"
        token = f"{spaced}|{plain}" if self.thousands == " " else plain
        cents = rf"(?:{re.escape(self.decimal)}(?P<cents>\d{{1,2}}))?"
        whole = rf"\d{{1,3}}(?:{group}\d{{3}})+|\d+" if group else r"\d+"
        readings = (
            re.fullmatch(rf"(?P<whole>{whole}){cents}", found)
            for found in re.findall(rf"(?<!\d)(?<!\d[.,'\u2019])(?:{token})", text, re.ASCII)
        )
        return [
            f"{Decimal(re.sub(r'\D', '', read['whole']))}.{(read['cents'] or '').ljust(2, '0')}"
            for read in readings
            if read
        ]


class RewriteFacts(Strict):
    sites: Sites
    money_words: WordList
    offer_words: WordList
    price_format: PriceFormat
