"""The `newsletter-agent` command."""

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from newsletter_agent.deadline import work_is_left_running
from newsletter_agent.draft import SavedDraft, Source
from newsletter_agent.errors import RunError, UsageError
from newsletter_agent.facts import read_facts
from newsletter_agent.flow import write_checked_draft
from newsletter_agent.model import set_up_model
from newsletter_agent.post import read_address, read_post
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
    return parser


def write_draft(url: str, facts_file: Path, folder: Path, model_name: str | None) -> Path:
    """Everything that can be wrong with the request is looked at before any request."""
    if not model_name:
        raise UsageError(f"Name a model with --model or {MODEL_VARIABLE}. There is no default.")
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


def run(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    model_name = options.model or os.environ.get(MODEL_VARIABLE)
    try:
        path = write_draft(options.address, options.facts, options.out, model_name)
    except RunError as error:
        print(error, file=sys.stderr)
        return error.code
    print(path)
    return 0


def main() -> None:
    code = run()
    if work_is_left_running():
        # LangChain waits in threads that Python joins before it ends, so a model
        # that never answers would keep the command open after its time is up.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)
