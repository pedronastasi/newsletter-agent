"""Write, check, and write once more or stop: the graph LangGraph runs."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, convert_to_messages
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from newsletter_agent import prompt
from newsletter_agent.checks import Refusal, check
from newsletter_agent.draft import Draft, shape_for_the_model
from newsletter_agent.errors import RunError
from newsletter_agent.facts import Facts
from newsletter_agent.model import Answer, ask
from newsletter_agent.post import Post

MOST_ATTEMPTS = 2

# Who says it, and what.
type Message = tuple[Literal["system", "human", "ai"], str]


@dataclass(frozen=True)
class CheckedDraft[D: BaseModel]:
    draft: D
    attempts: int


class RefusedError(RunError):
    """Every draft the model wrote was refused."""

    def __init__(self, attempts: int, refusals: Sequence[Refusal]) -> None:
        reasons = "".join(f"\n- {refusal}" for refusal in refusals)
        super().__init__(f"The model's draft was refused {attempts} times:{reasons}")
        self.refusals = tuple(refusals)


class _State(TypedDict):
    attempts: int
    answer: Answer | None
    draft: BaseModel | None
    refusals: list[Refusal]


class _Change(TypedDict, total=False):
    attempts: int
    answer: Answer
    draft: BaseModel
    refusals: list[Refusal]


def write_checked_draft(model: BaseChatModel, facts: Facts, post: Post) -> CheckedDraft[Draft]:
    """A draft about the post that passed every check, or an error that says why not."""
    request: list[Message] = [
        ("system", prompt.instructions(facts)),
        ("human", prompt.material(post)),
    ]
    return write_checked(model, request, Draft, lambda answer: check(answer, facts, post.url))


def write_checked[D: BaseModel](
    model: BaseChatModel,
    request: Sequence[Message],
    shape: type[D],
    check_draft: Callable[[object], D | list[Refusal]],
) -> CheckedDraft[D]:
    """Ask for a draft in that shape, and once more with the reasons when it is refused."""

    def write(state: _State) -> _Change:
        messages = convert_to_messages(request)
        if state["answer"] is not None:
            messages += [
                AIMessage(state["answer"].text),
                HumanMessage(prompt.correction(state["refusals"])),
            ]
        answer = ask(model, messages, shape_for_the_model(shape))
        return {"answer": answer, "attempts": state["attempts"] + 1}

    def check_answer(state: _State) -> _Change:
        answer = state["answer"]
        result = check_draft(answer.content if answer else None)
        return {"refusals": result} if isinstance(result, list) else {"draft": result}

    def next_step(state: _State) -> str:
        if state["draft"] is None and state["attempts"] < MOST_ATTEMPTS:
            return "write"
        return END

    graph = StateGraph(_State)
    graph.add_node("write", write)
    graph.add_node("check", check_answer)
    graph.add_edge(START, "write")
    graph.add_edge("write", "check")
    graph.add_conditional_edges("check", next_step, ["write", END])

    nothing_yet: _State = {"attempts": 0, "answer": None, "draft": None, "refusals": []}
    end = graph.compile().invoke(nothing_yet)
    draft = end["draft"]
    if not isinstance(draft, shape):
        raise RefusedError(end["attempts"], end["refusals"])
    return CheckedDraft(draft=draft, attempts=end["attempts"])
