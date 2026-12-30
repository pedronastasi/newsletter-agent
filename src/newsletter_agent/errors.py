"""The two ways a run ends without a draft, and how a broken input is described."""

from pydantic import ValidationError


class RunError(Exception):
    """The post, the model or the checks failed: exit code 1."""

    code = 1


class UsageError(RunError):
    """The address, an option, a setting or the facts file is wrong: exit code 2."""

    code = 2


def broken_rules(error: ValidationError) -> list[tuple[str, str, object]]:
    """The place, the rule and the value of each fault a schema found."""
    return [
        (".".join(map(str, fault["loc"])) or "the whole", fault["msg"], fault["input"])
        for fault in error.errors()
    ]
