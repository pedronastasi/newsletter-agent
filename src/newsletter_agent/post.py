"""Reads one published post from a WordPress site, as plain text."""

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Annotated
from urllib.parse import unquote, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from newsletter_agent.address import https_host
from newsletter_agent.deadline import OverdueError, within
from newsletter_agent.errors import RunError, UsageError
from newsletter_agent.facts import Facts

BLOG_SECONDS = 10.0
LARGEST_ANSWER = 2_000_000
LONGEST_POST = 40_000

# Their content is code or a fallback, not text a visitor reads.
_UNREAD = {"script", "style", "iframe", "noembed", "noframes", "noscript", "template"}
_BLOCKS = {
    *("address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption"),
    *("figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main"),
    *("ol", "p", "pre", "section", "table", "td", "th", "tr", "ul"),
}


@dataclass(frozen=True)
class PostAddress:
    host: str
    slug: str
    path: str


@dataclass(frozen=True)
class Post:
    id: int
    url: str
    title: str
    text: str


class _Answered(BaseModel):
    """What the agent uses of a WordPress answer, which holds much more."""

    model_config = ConfigDict(strict=True)


class _Title(_Answered):
    rendered: str


class _Content(_Answered):
    rendered: str
    protected: bool


class _WordPressPost(_Answered):
    id: Annotated[int, Field(gt=0)]
    link: str
    title: _Title
    content: _Content


_ANSWER = TypeAdapter(list[_WordPressPost])


class _PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._unread: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _UNREAD:
            self._unread.append(tag)
        elif tag in _BLOCKS:
            self.pieces.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # HTML ignores the slash of `<script/>`: what follows is still a script.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self._unread:
            if tag == self._unread[-1]:
                self._unread.pop()
        elif tag in _BLOCKS:
            self.pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._unread:
            # A line break in the source is only a space; blocks make the lines.
            self.pieces.append(re.sub(r"\s+", " ", data))


def plain_text(html: str) -> str:
    parser = _PlainText()
    parser.feed(html)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.pieces).split("\n"))
    return "\n".join(line for line in lines if line)


def _path(url: str) -> str:
    return unquote(urlsplit(url).path).rstrip("/")


def _has_more_than_a_path(url: str) -> bool:
    return "?" in url or "#" in url


def read_address(url: str, facts: Facts) -> PostAddress:
    host = https_host(url)
    if host is None:
        raise UsageError("The address must be https, with no user name, password or port.")
    if host not in facts.sites:
        raise UsageError(f"The host {host} is not one of the sites in the facts file.")
    if _has_more_than_a_path(url):
        raise UsageError("The address must have no `?` or `#` part.")
    path = _path(url)
    slug = path.rpartition("/")[2]
    if not slug:
        raise UsageError("The address must end in the post's slug.")
    return PostAddress(host=host, slug=slug, path=path)


def _download(address: PostAddress) -> bytes:
    # httpx sends what a `.netrc` holds only to who asks for it, and a test holds it
    # to that. The proxy variables are obeyed, for whoever needs one.
    with (
        httpx.Client(follow_redirects=False, timeout=BLOG_SECONDS) as client,
        client.stream(
            "GET",
            f"https://{address.host}/wp-json/wp/v2/posts",
            params={"slug": address.slug},
            headers={"Accept": "application/json", "User-Agent": "newsletter-agent"},
        ) as response,
    ):
        if response.is_redirect:
            raise RunError("The blog answered with a redirect, which is not followed.")
        if response.status_code != httpx.codes.OK:
            raise RunError(f"The blog answered with the status {response.status_code}.")
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > LARGEST_ANSWER:
                raise RunError(f"The blog's answer is over {LARGEST_ANSWER:,} bytes.")
        return bytes(body)


def read_post(address: PostAddress) -> Post:
    """Ask the blog for the post, or say why it cannot be used."""
    try:
        body = within(BLOG_SECONDS, lambda: _download(address))
    except OverdueError as error:
        raise RunError(f"The blog did not answer within {BLOG_SECONDS:g} seconds.") from error
    except httpx.HTTPError as error:
        raise RunError(f"The blog did not answer ({type(error).__name__}).") from error
    try:
        found = _ANSWER.validate_json(body)
    except ValidationError as error:
        raise RunError("The blog's answer is not a list of WordPress posts.") from error
    if len(found) != 1:
        raise RunError(f"The blog has {len(found)} published posts at that address, not one.")
    post = found[0]
    same_page = https_host(post.link) == address.host and _path(post.link) == address.path
    if not same_page or _has_more_than_a_path(post.link):
        raise RunError("The post the blog answered with has another address.")
    if post.content.protected:
        raise RunError("The post is protected by a password.")
    title, text = plain_text(post.title.rendered), plain_text(post.content.rendered)
    if not text:
        raise RunError("The post has no text.")
    if len(title) + len(text) > LONGEST_POST:
        raise RunError(f"The post is over {LONGEST_POST:,} characters.")
    return Post(id=post.id, url=post.link, title=title, text=text)
