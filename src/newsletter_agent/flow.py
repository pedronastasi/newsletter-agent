"""Write, check, and write once more or stop: the graph LangGraph runs."""

from dataclasses import dataclass
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from newsletter_agent import prompt
from newsletter_agent.checks import Refusal, check
from newsletter_agent.draft import Draft
from newsletter_agent.errors import RunError
from newsletter_agent.facts import Facts
from newsletter_agent.model import Answer, ask
from newsletter_agent.post import Post

MOST_ATTEMPTS = 2


@dataclass(frozen=True)
class CheckedDraft:
    draft: Draft
    attempts: int


class _State(TypedDict):
    attempts: int
    answer: Answer | None
    draft: Draft | None
    refusals: list[Refusal]


class _Change(TypedDict, total=False):
    attempts: int
    answer: Answer
    draft: Draft
    refusals: list[Refusal]


def write_checked_draft(model: BaseChatModel, facts: Facts, post: Post) -> CheckedDraft:
    """A draft that passed every check, or an error that says why there is none."""

    def write(state: _State) -> _Change:
        messages: list[BaseMessage] = [
            SystemMessage(prompt.instructions(facts)),
            HumanMessage(prompt.material(post)),
        ]
        if state["answer"] is not None:
            messages += [
                AIMessage(state["answer"].text),
                HumanMessage(prompt.correction(state["refusals"])),
            ]
        return {"answer": ask(model, messages), "attempts": state["attempts"] + 1}

    def check_answer(state: _State) -> _Change:
        answer = state["answer"]
        result = check(answer.content if answer else None, facts, post.url)
        return {"draft": result} if isinstance(result, Draft) else {"refusals": result}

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
    if end["draft"] is None:
        reasons = "".join(f"\n- {refusal}" for refusal in end["refusals"])
        raise RunError(f"The model's draft was refused {end['attempts']} times:{reasons}")
    return CheckedDraft(draft=end["draft"], attempts=end["attempts"])
