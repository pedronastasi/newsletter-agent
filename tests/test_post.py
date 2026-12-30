"""How a post becomes plain text.

specs/001-one-post-becomes-one-checked-draft.md § Verification
"""

import pytest

from newsletter_agent.post import plain_text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("<p>One</p><p>two</p>", "One\ntwo"),
        ("One<br/>two", "One\ntwo"),
        ("<li>One\n  line</li>", "One line"),
        ("in<em>side</em>", "inside"),
        ("5 &lt; 6 &amp; 7", "5 < 6 & 7"),
        ("a<!-- hidden -->b", "ab"),
        ("<script>if (a < b) { x() }</script>after", "after"),
        ("<script/>x()</script>after", "after"),
        ("<STYLE>p { }</STYLE>after", "after"),
        ("<iframe><b>old browser</b></iframe>after", "after"),
        ("<noscript><img src='x'>twice</noscript>after", "after"),
        ("<template><template>x</template>y</template>after", "after"),
        ("before<script>never closed", "before"),
        ("before<b", "before"),
    ],
)
def test_only_what_a_visitor_reads_is_left(html: str, text: str) -> None:
    """(specs/001 V7)"""
    assert plain_text(html) == text
