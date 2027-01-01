"""Answers or declines every open rewrite, oldest first, then ends.

Nothing written here holds any of the email or of staff's words: the output of a
scheduled command ends in a log (C1).
"""

import sys

from newsletter_agent.backend import Backend, DeclineReason
from newsletter_agent.context import Context, Rewrite, read_context
from newsletter_agent.draft import CourseLink, RewrittenDraft
from newsletter_agent.errors import WHOLE, DeclinedError, RunError
from newsletter_agent.flow import RefusedError
from newsletter_agent.rewrite_facts import RewriteFacts
from newsletter_agent.rewriter import RefusedSubmission, Rewriter
from newsletter_agent.state import State

_FIELDS = {
    field.alias
    for shape in (RewrittenDraft, CourseLink)
    for field in shape.model_fields.values()
    if field.alias
}


def _field(place: str) -> str:
    """Where a fault is, unless the place is a name the model made up."""
    parts = place.split(".")
    if place == WHOLE or all(part.isdecimal() or part in _FIELDS for part in parts):
        return place
    return "a field the shape does not have"


class RewriteRun:
    """One run of the command. `run` returns its exit code."""

    def __init__(
        self, backend: Backend, rewriter: Rewriter, facts: RewriteFacts, state: State
    ) -> None:
        self._backend = backend
        self._rewriter = rewriter
        self._facts = facts
        self._state = state
        # Every open rewrite seen, and those that need nothing more in this run.
        self._seen: set[int] = set()
        self._finished: set[int] = set()
        self._failed = False

    def run(self) -> int:
        try:
            while rewrite := self._oldest(context := self._read()):
                self._answer(rewrite, context)
        except RunError as error:
            self._failed = True
            print(error, file=sys.stderr)
            for left in sorted(self._seen - self._finished):
                self._say(left, "not answered, the run ended before it")
        return 1 if self._failed else 0

    def _read(self) -> Context:
        """Read before each submission is written: prices change, and staff take requests back."""
        context = read_context(self._backend.context(), self._facts.sites)
        open_ids = context.open_ids()
        for gone in sorted(self._seen - self._finished - open_ids):
            self._finish(gone, "dropped, it is no longer open")
        self._seen |= open_ids
        self._state.forget_all_but(open_ids)
        return context

    def _oldest(self, context: Context) -> Rewrite | None:
        waiting = [it for it in context.rewrites if it.id not in self._finished]
        return min(waiting, key=lambda it: it.id, default=None)

    def _answer(self, rewrite: Rewrite, context: Context) -> None:
        if reason := self._state.given_up(rewrite.id):
            self._decline(rewrite.id, reason, f"an earlier run gave it up ({reason})")
            return
        refused = self._submit(rewrite, context, None)
        if refused is None:
            return
        # The refused text is known only to this run, so it does not wait for the next.
        context = self._read()
        again = context.rewrite(rewrite.id)
        if again is not None:
            self._submit(again, context, refused)

    def _submit(
        self, rewrite: Rewrite, context: Context, earlier: RefusedSubmission | None
    ) -> RefusedSubmission | None:
        """Write and submit once. Returns the refusal that leaves a second try, if any."""
        draft = self._write(rewrite, context, earlier)
        if draft is None:
            return None
        try:
            answer = self._backend.submit({"kind": "rewrite", "id": rewrite.id}, draft.content())
        except RunError:
            # It may have arrived. The next run reads what became of it.
            self._fail(rewrite.id, "not answered, the backend failed")
            raise
        match answer.outcome:
            case "accepted":
                self._finished.add(rewrite.id)
                print(rewrite.id, flush=True)
            case "already_drafted":
                self._drop(rewrite.id)
            case "unknown_request":
                self._fail(rewrite.id, "not answered, the backend does not know it")
            case "malformed":
                self._give_up(
                    rewrite.id, "submission_invalid", "the backend does not accept its shape (400)"
                )
            case "refused" if earlier or rewrite.reasons:
                reasons = ", ".join(answer.reasons)
                self._fail(rewrite.id, f"not answered, the backend refused it twice: {reasons}")
            case "refused":
                return RefusedSubmission(draft, answer.reasons)
        return None

    def _write(
        self, rewrite: Rewrite, context: Context, earlier: RefusedSubmission | None
    ) -> RewrittenDraft | None:
        try:
            return self._rewriter.write(rewrite, context.courses, earlier).draft
        except RefusedError as error:
            # Each fault by its reason and field: the words that caused it stay out.
            faults = dict.fromkeys(f"{it.reason} in {_field(it.place)}" for it in error.refusals)
            why = f"its drafts were refused: {', '.join(faults)}"
            self._give_up(rewrite.id, "checks_refused", why)
        except DeclinedError:
            self._give_up(rewrite.id, "model_declined", "the model declined to write it")
        except RunError as error:
            self._fail(rewrite.id, f"not answered. {error}")
        return None

    def _give_up(self, rewrite_id: int, reason: DeclineReason, why: str) -> None:
        try:
            # Before the decline, so a run killed in between forgets nothing.
            self._state.give_up(rewrite_id, reason)
        except RunError:
            self._fail(rewrite_id, f"not declined, {why}")
            raise
        self._decline(rewrite_id, reason, why)

    def _decline(self, rewrite_id: int, reason: DeclineReason, why: str) -> None:
        """Give the draft back to staff. One that fails waits in the state file."""
        try:
            answer = self._backend.decline(rewrite_id, reason)
        except RunError as error:
            self._fail(rewrite_id, f"not declined, {why}. {error}")
            return
        if answer == "already_drafted":
            self._drop(rewrite_id)
        elif reason == "submission_invalid":
            # The two projects disagree, which staff cannot mend.
            self._fail(rewrite_id, f"declined, {why}")
        else:
            self._finish(rewrite_id, f"declined, {why}")

    def _drop(self, rewrite_id: int) -> None:
        self._finish(rewrite_id, "dropped, it was taken back or already answered")

    def _fail(self, rewrite_id: int, what: str) -> None:
        self._failed = True
        self._finish(rewrite_id, what)

    def _finish(self, rewrite_id: int, what: str) -> None:
        self._finished.add(rewrite_id)
        self._say(rewrite_id, what)

    def _say(self, rewrite_id: int, what: str) -> None:
        print(f"Rewrite {rewrite_id}: {what}", file=sys.stderr, flush=True)
