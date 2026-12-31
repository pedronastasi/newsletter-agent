"""Has the model write one submission of a rewrite, and checks it."""

from collections.abc import Sequence
from dataclasses import dataclass

from newsletter_agent import prompt, rewrite_prompt, staffs_words
from newsletter_agent.address import https_host
from newsletter_agent.checks import Item, Rules, check_against
from newsletter_agent.context import Course, Rewrite
from newsletter_agent.draft import RewrittenDraft
from newsletter_agent.flow import CheckedDraft, Message, write_checked
from newsletter_agent.model import Model
from newsletter_agent.rewrite_facts import RewriteFacts


@dataclass(frozen=True)
class RefusedSubmission:
    """A draft the backend refused in this run, and why."""

    draft: RewrittenDraft
    reasons: tuple[str, ...]


class Rewriter:
    def __init__(self, model: Model, facts: RewriteFacts) -> None:
        self._model = model
        self._facts = facts

    def write(
        self,
        rewrite: Rewrite,
        courses: Sequence[Course],
        refused: RefusedSubmission | None = None,
    ) -> CheckedDraft[RewrittenDraft]:
        """A draft that passed the agent's checks, or an error that says why not."""
        rules = self.rules(rewrite, courses)
        return write_checked(
            self._model,
            self._messages(rewrite, courses, refused),
            RewrittenDraft,
            lambda answer: check_against(rules, answer),
        )

    def rules(self, rewrite: Rewrite, courses: Sequence[Course]) -> Rules[RewrittenDraft]:
        facts = self._facts
        words = rewrite.staffs_words
        # An offer already in the text may stay; a price may not.
        offers = [*words, *rewrite.content.read_by_subscribers]
        return Rules(
            shape=RewrittenDraft,
            keys_field="courseKeys",
            items=[self._item(course) for course in courses],
            money_words=facts.money_words,
            offer_words=staffs_words.offer_words_not_in(offers, facts),
            links=self._links(rewrite),
            prices=staffs_words.prices(words, facts),
            percentages=staffs_words.percentages(offers),
            unknown_item="not the key of a course",
            unknown_price=(
                "neither the exact price of a course in `courseKeys` nor a price staff wrote"
            ),
            unknown_offer="an offer neither in staff's words nor in the current text",
            unknown_link=(
                "neither the url of a course in `courseKeys`, nor a link of the current text or "
                "of staff on the business's sites"
            ),
        )

    def _item(self, course: Course) -> Item:
        written = self._facts.price_format.written
        return Item(
            key=course.key,
            prices=tuple(written(product.price) for product in course.products),
            links=tuple(product.url for product in course.products),
        )

    def _links(self, rewrite: Rewrite) -> list[str]:
        links = [link.url for link in rewrite.content.links]
        links += staffs_words.addresses(rewrite.staffs_words)
        if rewrite.request and rewrite.request.post_url:
            links.append(rewrite.request.post_url)
        return [link for link in links if https_host(link) in self._facts.sites]

    def _messages(
        self, rewrite: Rewrite, courses: Sequence[Course], refused: RefusedSubmission | None
    ) -> list[Message]:
        prices = staffs_words.prices(rewrite.staffs_words, self._facts)
        # Beside the text they are about, the reasons are not given a second time.
        earlier = () if refused else rewrite.reasons
        messages: list[Message] = [
            ("system", rewrite_prompt.rules(courses, self._facts.price_format)),
            ("human", rewrite_prompt.current_text(rewrite)),
            ("human", rewrite_prompt.staffs_message(rewrite, prices, earlier)),
        ]
        if refused:
            messages += [
                ("ai", rewrite_prompt.refused_text(refused.draft)),
                ("human", prompt.correction(rewrite_prompt.explained(refused.reasons))),
            ]
        return messages
