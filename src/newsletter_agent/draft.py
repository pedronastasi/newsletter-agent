"""The fixed shape of a draft, which has no place for HTML."""

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from newsletter_agent.text import not_blank

type Words = Annotated[str, AfterValidator(not_blank)]


class _Shape(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True, strict=True)


class Link(_Shape):
    label: Words = Field(max_length=40, description="What the reader sees.")
    url: str = Field(description="The post's address or the url of a product in `products`.")


class Draft(_Shape):
    """What the model writes."""

    reason: Words = Field(
        max_length=500, description="Why this email is worth sending, for its reviewer."
    )
    products: list[str] = Field(
        max_length=3, description="The keys of the products the email promotes; may be empty."
    )
    subject: Words = Field(max_length=80, description="The subject of the email.")
    preview_text: Words = Field(
        max_length=150, description="The line an inbox shows after the subject."
    )
    heading: Words = Field(max_length=80, description="The heading of the email.")
    paragraphs: list[Annotated[Words, Field(max_length=600)]] = Field(
        min_length=1, max_length=8, description="The body, one plain paragraph per item."
    )
    button: Link = Field(description="The main link.")
    second_link: Link | None = Field(description="Another link, or null.")


# The agent's own fields are filled in by their Python names.
_BY_NAME = ConfigDict(validate_by_name=True, validate_by_alias=True)


class Source(_Shape):
    model_config = _BY_NAME

    kind: Literal["post"] = "post"
    post_id: int
    url: str


class SavedDraft(Draft):
    """A draft with the fields the agent adds, never the model."""

    model_config = _BY_NAME

    source: Source
    model: str
    created_at: str
    attempts: int


# Some providers refuse a schema with these, so the model reads them as words
# and the check applies them.
_LIMITS = {
    "minItems": "Items: at least {}.",
    "maxItems": "Items: at most {}.",
    "maxLength": "Characters: at most {}.",
}


def _simplified(node: dict[str, Any], definitions: dict[str, Any]) -> dict[str, Any]:
    """A schema with its limits in words and its definitions put in place."""
    if "$ref" in node:
        beside = {key: value for key, value in node.items() if key != "$ref"}
        target = definitions[node["$ref"].rpartition("/")[2]]
        return _simplified({**target, **beside}, definitions)
    simple = {key: value for key, value in node.items() if key not in _LIMITS and key != "$defs"}
    limits = [words.format(node[key]) for key, words in _LIMITS.items() if key in node]
    if limits:
        simple["description"] = " ".join([*filter(None, [node.get("description")]), *limits])
    if "properties" in node:
        simple["properties"] = {
            name: _simplified(value, definitions) for name, value in node["properties"].items()
        }
    if "items" in node:
        simple["items"] = _simplified(node["items"], definitions)
    if "anyOf" in node:
        simple["anyOf"] = [_simplified(option, definitions) for option in node["anyOf"]]
    return simple


def shape_for_the_model() -> dict[str, Any]:
    """The draft's JSON schema, in the parts every provider accepts."""
    schema = Draft.model_json_schema(by_alias=True)
    simple = _simplified(schema, schema["$defs"])
    return {**simple, "title": "newsletter_draft", "description": "The newsletter email."}
