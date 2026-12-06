"""An address on a page breaks between segments, never inside one."""

from __future__ import annotations

from app.web.document import url_breaks

ADDRESS = "https://www.chess.com/member/octocat"


def test_a_break_opportunity_follows_every_slash() -> None:
    rendered = str(url_breaks(ADDRESS))

    assert rendered.replace("<wbr>", "") == ADDRESS, "the address itself is unchanged"
    assert str(url_breaks(ADDRESS)).split("<wbr>") == [
        "https://www.chess.com/",
        "member/",
        "octocat",
    ], "a line may not end at the scheme alone, and never inside a segment"


def test_every_break_lands_after_a_slash() -> None:
    parts = str(url_breaks(ADDRESS)).split("<wbr>")

    assert all(part.endswith("/") for part in parts[:-1]), "each line ends where a segment ends"
    assert parts[-1] == ADDRESS.rsplit("/", 1)[-1]


def test_an_empty_value_renders_nothing() -> None:
    assert str(url_breaks(None)) == ""
    assert str(url_breaks("")) == ""


def test_the_text_is_escaped_before_the_opportunities_are_added() -> None:
    rendered = str(url_breaks("https://example.test/a?x=1&y=<b>"))

    assert "<b>" not in rendered, "a value in the address cannot introduce markup"
    assert "&lt;b&gt;" in rendered
