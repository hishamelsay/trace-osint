"""An address in the report's table breaks between segments, never inside one."""

from __future__ import annotations

from app.results.export import _break_url

FONT = "Courier"
SIZE = 7.2


def test_a_long_address_breaks_after_a_slash() -> None:
    url = "https://hub.docker.com/u/example-user-0000"

    pieces = _break_url(url, width=180, font=FONT, size=SIZE)

    assert "".join(pieces) == url, "the pieces must reassemble into the address"
    assert len(pieces) > 1, "a 43 character address does not fit 180 points at Courier 7.2"
    assert all(piece.endswith("/") for piece in pieces[:-1]), (
        "every break but the last lands after a slash, so the line reads as a continuing address"
    )


def test_an_address_that_fits_stays_on_one_line() -> None:
    url = "https://github.com/octocat"

    assert _break_url(url, width=1000, font=FONT, size=SIZE) == [url]


def test_a_single_segment_wider_than_the_column_is_left_whole() -> None:
    url = "https://example.test/" + "a" * 200

    pieces = _break_url(url, width=180, font=FONT, size=SIZE)

    assert "".join(pieces) == url
    assert pieces[-1] == "a" * 200, "an unbreakable segment is handed to the paragraph whole"
