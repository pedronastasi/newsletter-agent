"""The two ways a run ends without a draft, and how a broken input is described."""

from pydantic import ValidationError

# The place of a fault in no field, but in all of an input.
WHOLE = "the whole"


class RunError(Exception):
    """The post, the model or the checks failed: exit code 1."""

    code = 1


class UsageError(RunError):
    """The address, an option, a setting or the facts file is wrong: exit code 2."""

    code = 2


class DeclinedError(RunError):
    """The model answered that it will not write this."""


def broken_rules(error: ValidationError) -> list[tuple[str, str, object]]:
    """The place, the rule and the value of each fault a schema found."""
    return [
        (".".join(map(str, fault["loc"])) or WHOLE, fault["msg"], fault["input"])
        for fault in error.errors()
    ]


def listed_rules(error: ValidationError) -> str:
    """The broken rules, one per line, without the values: they end on standard error."""
    return "".join(f"\n- {place}: {rule}" for place, rule, _ in broken_rules(error))
