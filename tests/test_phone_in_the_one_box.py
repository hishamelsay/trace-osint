"""One box, three kinds: a number typed into it is a number.

The search card accepted a username and an email and nothing else, and the script read
only an international number as a phone. So a number written the way it is written
locally - an Egyptian mobile, ``01022766042`` - went through as a username: 176 platforms
were asked about a handle nobody has, every one answered "not found", and the reader was
shown an absence for an account that was never the question.

Two things are pinned here. The card accepts a phone number at all (the API always did;
the page did not list the kind), and the script reads a local number as a phone. The
second is the browser's own function, run in node, because a Python re-implementation of
a JavaScript regex proves nothing about what the browser will do.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from httpx import AsyncClient

SCRIPT = Path("app/web/static/app.js").read_text(encoding="utf-8")
DETECT = re.compile(r"  function detect\(v\) \{(.*?)\n  \}", re.S)
NODE = shutil.which("node")


def _detect(values: list[str]) -> list[str | None]:
    """The script's own detect(), run where it runs: in JavaScript."""
    if NODE is None:  # pragma: no cover - the development box has node
        pytest.skip("node is not installed, so the browser function cannot be run")
    body = DETECT.search(SCRIPT)
    assert body is not None, "app.js no longer has the detect() the search card uses"
    program = (
        "function detect(v) {" + body.group(1) + "\n  }\n"
        "console.log(JSON.stringify(" + json.dumps(values) + ".map(detect)));"
    )
    out = subprocess.run([NODE, "-e", program], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_browser_reads_a_local_number_as_a_phone() -> None:
    """The number the reader typed, in the form the reader typed it."""
    assert _detect(["01022766042"]) == ["phone"]
    assert _detect(["0102 276 6042"]) == ["phone"]


def test_the_browser_reads_an_international_number_as_a_phone() -> None:
    assert _detect(["+20 102 276 6042"]) == ["phone"]
    assert _detect(["+12025550143"]) == ["phone"]


def test_the_browser_still_reads_a_handle_and_an_address_as_themselves() -> None:
    """A number-shaped rule must not swallow the other two kinds."""
    assert _detect(["octocat"]) == ["username"]
    assert _detect(["example-user-0000"]) == ["username"]
    assert _detect(["person@example.com"]) == ["email"]
    assert _detect([""]) == [None]


async def test_the_search_card_accepts_a_phone_number(client: AsyncClient) -> None:
    """The page did not list the kind, so the card refused a number the API accepts."""
    page = await client.get("/")

    assert page.status_code == 200, page.text
    kinds = re.search(r'data-kinds="([^"]*)"', page.text)
    assert kinds is not None, "the search card no longer declares the kinds it accepts"
    assert "phone" in kinds.group(1).split(","), kinds.group(1)
    assert "username" in kinds.group(1).split(",")


async def test_a_number_typed_into_the_one_box_becomes_a_phone_target(client: AsyncClient) -> None:
    """What the reader typed is normalised to E.164 and recorded as a phone target."""
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": "01022766042"}]},
    )

    assert response.status_code == 201, response.text
    target = response.json()["targets"][0]
    assert target["kind"].lower().endswith("phone")
    assert target["value"] == "+201022766042"


async def test_a_number_that_cannot_be_parsed_says_so(client: AsyncClient) -> None:
    """A clear sentence, not a scan of a handle made of digits."""
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": "0102"}]},
    )

    assert response.status_code == 422, response.text
    message = json.dumps(response.json(), ensure_ascii=False).lower()
    assert "phone number" in message


async def test_the_phone_panel_names_the_line_type_in_the_page_language(client: AsyncClient) -> None:
    """``type: 1`` was the raw libphonenumber enum; the panel says the word, in both editions.

    The English word reached the Arabic page too, which put "mobile" inside an Arabic
    row. The panel now carries a catalogue key for the line type, so each edition says
    the word it has for it and neither prints the number the library returns.
    """
    response = await client.post(
        "/api/investigations",
        json={"targets": [{"kind": "phone", "value": "01022766042"}], "label": "phone panel"},
    )
    assert response.status_code == 201, response.text
    investigation_id = response.json()["id"]

    for language, word, wrong in (("en", "mobile", "موبايل"), ("ar", "موبايل", "mobile")):
        page = await client.get(f"/investigations/{investigation_id}", params={"lang": language})
        assert page.status_code == 200, page.text
        assert word in page.text, f"the {language} page does not name the line type"
        assert f">{wrong}<" not in page.text, f"the {language} page uses the other edition's word"
    # The library's own value is a number, and a number is not a line type.
    assert ">1<" not in page.text
