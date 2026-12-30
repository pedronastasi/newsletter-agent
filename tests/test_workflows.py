"""Everything the workflows run is pinned, since a tag can be moved to other code."""

import re
from pathlib import Path

import pytest

WORKFLOWS = sorted((Path(__file__).parent.parent / ".github" / "workflows").glob("*.yml"))


def unpinned(found: str, pinned: str, workflow: Path) -> list[str]:
    names: list[str] = re.findall(found, workflow.read_text(), re.MULTILINE)
    return [name for name in names if not re.search(pinned, name)]


def test_there_are_workflows_to_check() -> None:
    assert WORKFLOWS


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_actions_are_pinned_to_a_commit(workflow: Path) -> None:
    assert unpinned(r"^\s*(?:- )?uses:\s*(\S+)", r"@[0-9a-f]{40}$", workflow) == []


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_containers_are_pinned_to_a_digest(workflow: Path) -> None:
    assert unpinned(r"^\s*(?:container|image):\s*(\S+)", r"@sha256:[0-9a-f]{64}$", workflow) == []


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_npx_packages_are_pinned_to_a_version(workflow: Path) -> None:
    assert unpinned(r"npx\b.*?--package[ =](\S+)", r"@\d+\.\d+\.\d+$", workflow) == []


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_downloads_are_checked_against_a_checksum(workflow: Path) -> None:
    text = workflow.read_text()
    steps = [step for step in re.split(r"^ +- ", text, flags=re.MULTILINE) if "curl" in step]
    assert [step for step in steps if "sha256sum --check" not in step] == []
    assert "releases/latest" not in text
