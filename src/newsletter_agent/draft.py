"""The fixed shape of a draft, which has no place for HTML."""

import unicodedata
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from newsletter_agent.text import not_blank

type Words = Annotated[str, AfterValidator(not_blank)]


class _Shape(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True, strict=True)


# The rules that every kind of email shares.
Reason = Annotated[Words, Field(max_length=500)]
Subject = Annotated[Words, Field(max_length=80, description="The subject of the email.")]
PreviewText = Annotated[
    Words, Field(max_length=150, description="The line an inbox shows after the subject.")
]
Heading = Annotated[Words, Field(max_length=80, description="The heading of the email.")]
Paragraph = Annotated[Words, Field(max_length=600)]
Label = Annotated[Words, Field(max_length=40, description="What the reader sees.")]


def _on_one_line(value: str) -> str:
    # A lone surrogate cannot be sent at all.
    if any(unicodedata.category(character) in ("Cc", "Cs") for character in value):
        raise ValueError("must have no line break or control character")
    return value


def _plain_lines(value: str) -> str:
    _on_one_line(value.replace("\n", ""))
    return value


_OneLine = AfterValidator(_on_one_line)


class Link(_Shape):
    label: Label
    url: str = Field(description="The post's address or the url of a product in `products`.")


class Draft(_Shape):
    """What the model writes."""

    reason: Reason = Field(description="Why this email is worth sending, for its reviewer.")
    products: list[str] = Field(
        max_length=3, description="The keys of the products the email promotes; may be empty."
    )
    subject: Subject
    preview_text: PreviewText
    heading: Heading
    paragraphs: list[Paragraph] = Field(
        min_length=1, max_length=8, description="The body, one plain paragraph per item."
    )
    button: Link = Field(description="The main link.")
    second_link: Link | None = Field(description="Another link, or null.")


class CourseLink(_Shape):
    label: Annotated[Label, _OneLine]
    url: Annotated[str, _OneLine] = Field(
        max_length=2000, description="One of the links the rules allow, copied exactly."
    )


class RewrittenDraft(_Shape):
    """What the model writes when staff asked for a change; the backend's shape."""

    reason: Annotated[Reason, AfterValidator(_plain_lines)] = Field(
        description="What changed and what could not be done, for the staff who asked."
    )
    course_keys: list[str] = Field(
        max_length=3, description="The keys of the courses the email promotes, each once."
    )
    subject: Annotated[Subject, _OneLine]
    preview_text: Annotated[PreviewText, _OneLine]
    heading: Annotated[Heading, _OneLine]
    paragraphs: list[Annotated[Paragraph, _OneLine]] = Field(
        min_length=1, max_length=8, description="The body, one plain paragraph per item."
    )
    button: CourseLink = Field(description="The main link.")
    second_link: CourseLink | None = Field(description="Another link, or null.")

    @field_validator("course_keys")
    @classmethod
    def _each_course_once(cls, keys: list[str]) -> list[str]:
        if len(set(keys)) < len(keys):
            raise ValueError("must name each course once")
        return keys

    def content(self) -> dict[str, Any]:
        """The fields as the backend takes them: no second link rather than a null one."""
        return self.model_dump(by_alias=True, exclude_none=True)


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


def shape_for_the_model(draft: type[BaseModel] = Draft) -> dict[str, Any]:
    """The draft's JSON schema, in the parts every provider accepts."""
    schema = draft.model_json_schema(by_alias=True)
    simple = _simplified(schema, schema["$defs"])
    return {**simple, "title": "newsletter_draft", "description": "The newsletter email."}
