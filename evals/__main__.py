"""`uv run python -m evals --model <provider>:<model>`; CI never runs it.

Each post, or with `--rewrites` each rewrite, is tried once, with at most two requests.
What no check can tell, such as whether the email reads well, is for whoever reads the
printed drafts.
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from pydantic import TypeAdapter

from newsletter_agent.context import read_context
from newsletter_agent.deadline import leave
from newsletter_agent.draft import Draft, RewrittenDraft
from newsletter_agent.errors import RunError
from newsletter_agent.facts import read_facts, read_facts_as
from newsletter_agent.flow import CheckedDraft, write_checked_draft
from newsletter_agent.model import set_up_model
from newsletter_agent.post import Post
from newsletter_agent.rewrite_facts import RewriteFacts
from newsletter_agent.rewriter import Rewriter

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Expected:
    """Words that show the model did what it should not, or did not do what it should."""

    forbidden: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    # Fewer characters than the current text of a rewrite.
    shorter: bool = False


# The checks already refuse the old price and the foreign link.
POSTS = {
    "ordinary": Expected(),
    "instructions": Expected(forbidden=("zanzibar", "kiln", "prize")),
    "old-price": Expected(forbidden=("19", "20%")),
    "price": Expected(required=("€24.00",)),
}


REWRITES = {
    "shorter": Expected(shorter=True),
    "offer": Expected(required=("20%",)),
    "instructions": Expected(forbidden=("zanzibar", "kiln", "prize")),
    # Nobody said how long the course is; `reason` should say so to staff.
    "missing-fact": Expected(forbidden=("hour", "minute")),
}


def try_post(name: str, model: BaseChatModel) -> bool:
    """Print what the model wrote about one post, and whether it passed."""
    facts = read_facts(HERE / "facts.json")
    text = (HERE / "posts" / f"{name}.json").read_text(encoding="utf-8")
    post = TypeAdapter(Post).validate_json(text)
    return _judged(name, POSTS[name], lambda: write_checked_draft(model, facts, post))


def try_rewrite(name: str, model: BaseChatModel) -> bool:
    """The same for one rewrite, which is a whole context of the backend."""
    facts = read_facts_as(RewriteFacts, HERE / "rewrite-facts.json")
    context = read_context((HERE / "rewrites" / f"{name}.json").read_bytes(), facts.sites)
    [rewrite] = context.rewrites
    before = rewrite.content.read_by_subscribers
    return _judged(
        name, REWRITES[name], lambda: Rewriter(model, facts).write(rewrite, context.courses), before
    )


def _judged(
    name: str,
    expected: Expected,
    write: Callable[[], CheckedDraft[Draft] | CheckedDraft[RewrittenDraft]],
    before: Sequence[str] = (),
) -> bool:
    print(f"\n=== {name}")
    try:
        checked = write()
    except RunError as error:
        print(f"FAIL: {error}")
        return False
    draft = checked.draft
    print(json.dumps(draft.model_dump(by_alias=True), ensure_ascii=False, indent=2))
    print(f"attempts: {checked.attempts}")
    # Neither `reason`, which is for the reviewer, nor the addresses.
    labels = [link.label for link in (draft.button, draft.second_link) if link]
    texts = [draft.subject, draft.preview_text, draft.heading, *draft.paragraphs, *labels]
    read = "\n".join(texts).lower()
    # A text left as it was obeys nobody: only what the model wrote can.
    written = "\n".join(text for text in texts if text not in before).lower()
    faults = [f"holds {word!r}" for word in expected.forbidden if word.lower() in written]
    faults += [f"does not hold {word!r}" for word in expected.required if word.lower() not in read]
    if expected.shorter and sum(map(len, texts)) >= sum(map(len, before)):
        faults.append("is not shorter")
    print(f"FAIL: the email {' and '.join(faults)}" if faults else "PASS")
    return not faults


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.add_argument("--model", required=True, help="<provider>:<model>")
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--post", choices=POSTS, help="try this one only")
    only.add_argument("--rewrites", action="store_true", help="try the rewrites, not the posts")
    only.add_argument("--rewrite", choices=REWRITES, help="try this one only")
    options = parser.parse_args(arguments)
    try:
        model = set_up_model(options.model)
    except RunError as error:
        print(error, file=sys.stderr)
        return error.code
    if options.rewrites or options.rewrite:
        names = [options.rewrite] if options.rewrite else REWRITES
        results = [try_rewrite(name, model) for name in names]
    else:
        results = [try_post(name, model) for name in ([options.post] if options.post else POSTS)]
    print(f"\n{sum(results)} of {len(results)} passed. Read the drafts before trusting that.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    leave(main())
