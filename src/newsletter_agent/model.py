"""Talks to the model the user chose, through LangChain."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.exceptions import ModelRefusalError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage

from newsletter_agent.deadline import OverdueError, within
from newsletter_agent.errors import DeclinedError, RunError, UsageError

MODEL_SECONDS = 120.0


# So that only this module and `flow.py` need LangChain (ADR-0001).
type Model = BaseChatModel


@dataclass(frozen=True)
class Answer:
    """What the model wrote, and the same as text to show it again."""

    content: object
    text: str


def set_up_model(name: str) -> BaseChatModel:
    """Load the provider's package. No error from it is shown: it may hold the key."""
    provider, colon, model = name.partition(":")
    if not (provider and colon and model):
        raise UsageError("The model must be named as <provider>:<model>.")
    try:
        return init_chat_model(model, model_provider=provider)
    except ImportError as error:
        # LangChain's own text, which names the package to install.
        raise UsageError(f"{error}.") from error
    except Exception as error:
        raise UsageError(
            f"The provider {provider} could not be set up ({type(error).__name__}). Check that "
            "LangChain knows that name and that the key is in the variable its package reads."
        ) from error


def _as_text(raw: object) -> str:
    """An answer that is not in the shape, as the model wrote it."""
    if not isinstance(raw, AIMessage):
        return "(nothing)"
    calls = [call["args"] for call in (*raw.tool_calls, *raw.invalid_tool_calls)]
    written = [str(raw.text), *(json.dumps(call, ensure_ascii=False) for call in calls)]
    return "\n".join(filter(None, written)) or "(nothing)"


def ask(model: BaseChatModel, messages: Sequence[BaseMessage], shape: dict[str, Any]) -> Answer:
    """One request for a draft. Raises when there is no answer to check."""
    # The provider's own feature where the model has one. A package may otherwise
    # offer the shape as a tool that the model is free to ignore.
    native = bool(model.profile and model.profile.get("structured_output"))
    how = {"method": "json_schema"} if native else {}
    try:
        # The parsed answer is not trusted: it is checked like any other input.
        writer = model.with_structured_output(shape, include_raw=True, **how)
    except Exception as error:
        raise RunError("The model does not support structured output.") from error
    try:
        result = within(MODEL_SECONDS, lambda: writer.invoke(list(messages)))
    except OverdueError as error:
        raise RunError(f"The model did not answer within {MODEL_SECONDS:g} seconds.") from error
    except Exception as error:
        # Some packages raise a refusal, and others return it, as below.
        kind = DeclinedError if isinstance(error, ModelRefusalError) else RunError
        raise kind(f"The model answered with an error ({type(error).__name__}).") from error
    if not isinstance(result, dict):
        raise RunError("The model's package did not return an answer LangChain describes.")
    if isinstance(result.get("parsing_error"), ModelRefusalError):
        raise DeclinedError("The model declined to write about this post.")
    parsed = result.get("parsed")
    if parsed is None:
        text = _as_text(result.get("raw"))
        return Answer(content=text, text=text)
    return Answer(content=parsed, text=json.dumps(parsed, ensure_ascii=False, default=str))
