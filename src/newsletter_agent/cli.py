"""The `newsletter-agent` command."""

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from newsletter_agent.backend import BACKEND_VARIABLE, TOKEN_VARIABLE, Backend
from newsletter_agent.deadline import leave
from newsletter_agent.draft import SavedDraft, Source
from newsletter_agent.errors import RunError, UsageError
from newsletter_agent.facts import read_facts, read_facts_as
from newsletter_agent.flow import write_checked_draft
from newsletter_agent.model import set_up_model
from newsletter_agent.post import read_address, read_post
from newsletter_agent.rewrite_facts import RewriteFacts
from newsletter_agent.rewriter import Rewriter
from newsletter_agent.rewrites import RewriteRun
from newsletter_agent.state import AnotherRunError, State, only_run
from newsletter_agent.store import prepare_folder, refuse_existing, save

MODEL_VARIABLE = "NEWSLETTER_AGENT_MODEL"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="newsletter-agent", allow_abbrev=False)
    commands = parser.add_subparsers(required=True, metavar="command")
    draft = commands.add_parser(
        "draft", allow_abbrev=False, help="write one checked draft about one WordPress post"
    )
    draft.add_argument("address", help="the https address of the post")
    draft.add_argument("--facts", type=Path, required=True, help="the JSON file of facts")
    draft.add_argument("--out", type=Path, required=True, help="the folder to save the draft in")
    draft.add_argument(
        "--model", help=f"<provider>:<model>, as LangChain names them; or set {MODEL_VARIABLE}"
    )
    draft.set_defaults(command=_draft)
    rewrites = commands.add_parser(
        "rewrites", allow_abbrev=False, help="answer the rewrites staff ask for at the backend"
    )
    rewrites.add_argument(
        "--backend", help=f"the backend's https address and nothing else; or set {BACKEND_VARIABLE}"
    )
    rewrites.add_argument("--facts", type=Path, required=True, help="the JSON file of facts")
    rewrites.add_argument(
        "--state",
        type=Path,
        required=True,
        help="the JSON file of declines that may not have arrived",
    )
    rewrites.add_argument(
        "--model", help=f"<provider>:<model>, as LangChain names them; or set {MODEL_VARIABLE}"
    )
    rewrites.set_defaults(command=_rewrites)
    return parser


def _named_model(name: str | None) -> str:
    if not name:
        raise UsageError(f"Name a model with --model or {MODEL_VARIABLE}. There is no default.")
    return name


def write_draft(url: str, facts_file: Path, folder: Path, model_name: str) -> Path:
    """Everything that can be wrong with the request is looked at before any request."""
    facts = read_facts(facts_file)
    address = read_address(url, facts)
    model = set_up_model(model_name)
    prepare_folder(folder)

    post = read_post(address)
    path = folder / f"{address.host}-{post.id}.json"
    refuse_existing(path)
    checked = write_checked_draft(model, facts, post)
    saved = SavedDraft(
        **dict(checked.draft),
        source=Source(post_id=post.id, url=post.url),
        model=model_name,
        created_at=datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        attempts=checked.attempts,
    )
    save(saved, path)
    return path


def answer_rewrites(
    address: str | None, token: str | None, facts_file: Path, state_file: Path, model_name: str
) -> int:
    """Everything that can be wrong with the request is looked at before any request."""
    facts = read_facts_as(RewriteFacts, facts_file)
    backend = Backend(address, token)
    model = set_up_model(model_name)
    try:
        # One file under two names is still one file, and so has one lock.
        state_file = state_file.resolve()
    except (OSError, RuntimeError, ValueError) as error:
        raise UsageError(f"The state file cannot be read ({type(error).__name__}).") from error
    try:
        with only_run(state_file):
            state = State(state_file, backend.address)
            return RewriteRun(backend, Rewriter(model, facts), facts, state).run()
    except AnotherRunError:
        print("Another run is using this state file, so this one did nothing.", file=sys.stderr)
        return 0


def _draft(options: argparse.Namespace) -> int:
    model_name = _named_model(options.model or os.environ.get(MODEL_VARIABLE))
    print(write_draft(options.address, options.facts, options.out, model_name))
    return 0


def _rewrites(options: argparse.Namespace) -> int:
    return answer_rewrites(
        options.backend or os.environ.get(BACKEND_VARIABLE),
        os.environ.get(TOKEN_VARIABLE),
        options.facts,
        options.state,
        _named_model(options.model or os.environ.get(MODEL_VARIABLE)),
    )


def run(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    command: Callable[[argparse.Namespace], int] = options.command
    try:
        return command(options)
    except RunError as error:
        print(error, file=sys.stderr)
        return error.code


def main() -> None:
    leave(run())
