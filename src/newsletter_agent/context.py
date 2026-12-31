"""What the backend's context holds for a rewrite. Its other fields are ignored."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic.alias_generators import to_camel

from newsletter_agent.address import https_host
from newsletter_agent.backend import Code
from newsletter_agent.errors import RunError, broken_rules


class _Read(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, frozen=True, strict=True)


class CurrentLink(_Read):
    label: str
    url: str


class CurrentText(_Read):
    """The email to change. The backend checked it, so its limits are not repeated."""

    reason: str
    course_keys: list[str]
    subject: str
    preview_text: str
    heading: str
    paragraphs: list[str]
    button: CurrentLink
    second_link: CurrentLink | None = None

    @property
    def links(self) -> list[CurrentLink]:
        return [link for link in (self.button, self.second_link) if link]

    @property
    def read_by_subscribers(self) -> list[str]:
        labels = [link.label for link in self.links]
        return [self.subject, self.preview_text, self.heading, *self.paragraphs, *labels]


class FirstRequest(_Read):
    """What staff asked for when the draft began as a request."""

    id: int
    about: Literal["post", "course", "promotion"]
    post_url: str | None
    course_key: str | None
    note: str | None


class Rewrite(_Read):
    id: Annotated[int, Field(gt=0)]
    instructions: str
    content: CurrentText
    request: FirstRequest | None
    reasons: list[Code]

    @property
    def staffs_words(self) -> list[str]:
        note = self.request.note if self.request else None
        return [self.instructions, *([note] if note else [])]


class CourseProduct(_Read):
    modality: str
    price: Annotated[str, StringConstraints(pattern=r"^[0-9]+\.[0-9]{2}$")]
    url: str


class Course(_Read):
    key: str
    name: str
    products: list[CourseProduct]


class Context(_Read):
    rewrites: list[Rewrite]
    courses: list[Course]

    @model_validator(mode="after")
    def _keys_are_used_once(self) -> Self:
        keys = [course.key for course in self.courses]
        if len(set(keys)) < len(keys):
            raise ValueError("a course key is used more than once")
        return self

    def open_ids(self) -> set[int]:
        return {rewrite.id for rewrite in self.rewrites}

    def rewrite(self, wanted: int) -> Rewrite | None:
        return next((rewrite for rewrite in self.rewrites if rewrite.id == wanted), None)


def read_context(answer: bytes, sites: Sequence[str]) -> Context:
    """Check the answer whole, or say which rule it breaks and none of what it holds."""
    try:
        context = Context.model_validate_json(answer)
    except ValidationError as error:
        rules = "".join(f"\n- {place}: {rule}" for place, rule, _ in broken_rules(error))
        raise RunError(f"The backend's context is not in the shape expected:{rules}") from error
    for course in context.courses:
        if any(https_host(product.url) not in sites for product in course.products):
            raise RunError(
                "The backend's context has a course whose address is not https on one of the sites."
            )
    return context


def as_json_object(part: _Read) -> dict[str, Any]:
    return part.model_dump(by_alias=True, exclude_none=True)
