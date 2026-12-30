"""The `[tool.pytest]` table of pyproject.toml is read, not silently ignored."""

import warnings

import pytest


def test_the_strict_settings_are_in_force(pytestconfig: pytest.Config) -> None:
    assert pytestconfig.getini("testpaths") == ["tests"]
    assert pytestconfig.getini("filterwarnings") == ["error"]
    assert {"--strict-markers", "--strict-config"} <= set(pytestconfig.getini("addopts"))


def test_a_warning_is_an_error() -> None:
    with pytest.raises(UserWarning, match="invented"):
        warnings.warn("invented", stacklevel=1)
