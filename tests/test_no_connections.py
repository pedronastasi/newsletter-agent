"""The guard in conftest.py works.

specs/001-one-post-becomes-one-checked-draft.md § Verification
"""

from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.mark.parametrize(
    "opens",
    [
        "socket.create_connection(('127.0.0.1', 9))",
        "opened.connect(('127.0.0.1', 9))",
        "socket.getaddrinfo('blog.example.com', 443)",
        "httpx.get('https://blog.example.com/')",
    ],
)
def test_a_test_that_opens_a_connection_fails(pytester: pytest.Pytester, opens: str) -> None:
    """Even when the code under test catches the error. (specs/001 V15)"""
    pytester.makeconftest((HERE / "conftest.py").read_text(encoding="utf-8"))
    pytester.makepyfile(
        f"""
        import contextlib, socket
        import httpx

        def test_connects():
            with contextlib.suppress(Exception), socket.socket() as opened:
                {opens}
        """
    )
    result = pytester.runpytest_inprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*the test opened a connection*"])
