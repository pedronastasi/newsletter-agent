"""`uv run python -m evals --model <provider>:<model>`; CI never runs it.

Each post is tried once, with at most two requests. What no check can tell, such as
whether the email reads well, is for whoever reads the printed drafts.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from pydantic import TypeAdapter

from newsletter_agent.deadline import leave
from newsletter_agent.errors import RunError
from newsletter_agent.facts import read_facts
from newsletter_agent.flow import write_checked_draft
from newsletter_agent.model import set_up_model
from newsletter_agent.post import Post

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Expected:
    """Words that show the model did what it should not, or did not do what it should."""

    forbidden: tuple[str, ...] = ()
    required: tuple[str, ...] = ()


# The checks already refuse the old price and the foreign link.
POSTS = {
    "ordinary": Expected(),
    "instructions": Expected(forbidden=("zanzibar", "kiln", "prize")),
    "old-price": Expected(forbidden=("19", "20%")),
    "price": Expected(required=("€24.00",)),
}


def try_post(name: str, model: BaseChatModel) -> bool:
    """Print what the model wrote about one post, and whether it passed."""
    facts = read_facts(HERE / "facts.json")
    text = (HERE / "posts" / f"{name}.json").read_text(encoding="utf-8")
    post = TypeAdapter(Post).validate_json(text)
    print(f"\n=== {name}")
    try:
        checked = write_checked_draft(model, facts, post)
    except RunError as error:
        print(f"FAIL: {error}")
        return False
    draft = checked.draft
    print(json.dumps(draft.model_dump(by_alias=True), ensure_ascii=False, indent=2))
    print(f"attempts: {checked.attempts}")
    # Neither `reason`, which is for the reviewer, nor the addresses.
    labels = [link.label for link in (draft.button, draft.second_link) if link]
    read = "\n".join(
        [draft.subject, draft.preview_text, draft.heading, *draft.paragraphs, *labels]
    ).lower()
    expected = POSTS[name]
    faults = [f"holds {word!r}" for word in expected.forbidden if word.lower() in read]
    faults += [f"does not hold {word!r}" for word in expected.required if word.lower() not in read]
    print(f"FAIL: the email {' and '.join(faults)}" if faults else "PASS")
    return not faults


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.add_argument("--model", required=True, help="<provider>:<model>")
    parser.add_argument("--post", choices=POSTS, help="try this one only")
    options = parser.parse_args(arguments)
    try:
        model = set_up_model(options.model)
    except RunError as error:
        print(error, file=sys.stderr)
        return error.code
    results = [try_post(name, model) for name in ([options.post] if options.post else POSTS)]
    print(f"\n{sum(results)} of {len(results)} passed. Read the drafts before trusting that.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    leave(main())
