"""The facts file: the only source of prices and links."""

from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic.alias_generators import to_camel

from newsletter_agent.address import https_host, is_host_name
from newsletter_agent.errors import UsageError, broken_rules
from newsletter_agent.text import not_blank, quote


def _host_name(value: str) -> str:
    if not is_host_name(value):
        raise ValueError("must be a host name, such as shop.example.com")
    return value


def _has_digit(value: str) -> str:
    if not any(character.isdecimal() for character in value):
        raise ValueError("must hold at least one digit")
    return value


type Site = Annotated[str, StringConstraints(to_lower=True), AfterValidator(_host_name)]
type Text = Annotated[str, StringConstraints(strip_whitespace=True), AfterValidator(not_blank)]
type Price = Annotated[Text, AfterValidator(_has_digit)]


class Strict(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True, strict=True)


class Product(Strict):
    key: Text
    name: Text
    price: Price
    url: str


Sites = Annotated[list[Site], Field(min_length=1, max_length=10)]
WordList = Annotated[list[Text], Field(min_length=1)]


class Facts(Strict):
    sites: Sites
    products: list[Product] = Field(max_length=100)
    money_words: WordList
    offer_words: WordList

    @model_validator(mode="after")
    def _products_are_sound(self) -> Self:
        keys = [product.key for product in self.products]
        for key in keys:
            if keys.count(key) > 1:
                raise ValueError(f"the product key {quote(key)} is used more than once")
        for product in self.products:
            if https_host(product.url) not in self.sites:
                raise ValueError(
                    f"the url of the product {quote(product.key)} must be https, "
                    "with no port, on one of the sites"
                )
        return self


def read_facts(path: Path) -> Facts:
    return read_facts_as(Facts, path)


def read_facts_as[F: Strict](shape: type[F], path: Path) -> F:
    """Read and check the file, or say what is wrong with it."""
    try:
        # A byte order mark is what some editors on Windows add.
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError) as error:
        raise UsageError(f"The facts file cannot be read ({type(error).__name__}).") from error
    try:
        return shape.model_validate_json(text)
    except ValidationError as error:
        rules = "".join(f"\n- {place}: {rule}" for place, rule, _ in broken_rules(error))
        raise UsageError(f"The facts file is wrong:{rules}") from error
