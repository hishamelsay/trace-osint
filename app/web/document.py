"""The standalone HTML document: one report as one file (2026-12-06).

The HTML report used to exist only as a page the server rendered: there was no
way to save it, and a page that links to /static/trace.css is not a document you
can keep. This module builds the file. The stylesheet is inlined, the only script
is a theme toggle that touches nothing but the browser's own storage, and no
element asks any server for anything, so the file opens the same way in five
years on a machine that has never run this project.

It is built from the canonical JSON body, through the same view the PDF is built
from, and it prints the body's SHA-256. The bytes are what the download route
returns and what the server shows at /investigations/{id}/document: one
rendering, two ways of handing it over.

The Arabic edition is the same template with the Arabic catalogue: ``dir`` turns
to rtl, the strings change, and the layout follows from the stylesheet's
direction rules. Technical identifiers, platform names and URLs keep Latin script
inside ``unicode-bidi: isolate`` spans, so they read correctly inside an Arabic
line instead of being reordered by it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape

from app.collectors.registry import platform_label
from app.results.report_view import build_view
from app.web.i18n import catalogue

WEB_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = WEB_DIR / "templates"
STYLESHEET = WEB_DIR / "static" / "trace.css"

_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=select_autoescape(("html",)),
    undefined=StrictUndefined,
    trim_blocks=False,
    lstrip_blocks=False,
    keep_trailing_newline=True,
)

#: Where an address may be broken: after a slash, never inside a segment and never
#: inside the "//" of the scheme, so a line cannot end at "https://" alone.
_URL_BREAK = re.compile(r"(?<=[^/]/)(?<!:/)(?!/)")


def url_breaks(value: object) -> Markup:
    """The address with a break opportunity after every slash.

    A browser given no break opportunity inside a long address breaks it wherever it
    runs out of room, so a reader sees "https://www.chess.com/memb" over "er/octocat"
    and reads a rendering fault. With one after each slash the line ends between two
    segments and the address reads as continuing on the next line. The text of the
    address is unchanged; only the opportunities are added.
    """
    text = str(value or "")
    if not text:
        return Markup("")
    return Markup("<wbr>".join(escape(part) for part in _URL_BREAK.split(text)))


_ENV.filters["urlbreaks"] = url_breaks
# The document prints the same labels the page does: the id is the key.
_ENV.globals["plat"] = platform_label


def stylesheet() -> str:
    """The stylesheet, inlined into the file so it needs no request to be styled."""
    return STYLESHEET.read_text(encoding="utf-8")


def build_html(
    body: Mapping[str, Any],
    *,
    sha256: str,
    lang: str | None = None,
    links: Sequence[Mapping[str, str]] | None = None,
    css: str | None = None,
) -> bytes:
    """The report as a complete HTML file, from the body and nothing else.

    ``links`` is for a page the server shows (a language switch, a download): a
    downloaded file is handed none, because a link back into a server that is not
    running is not part of a document.
    """
    report = catalogue(lang)
    view = build_view(
        body, missing=report["missing"], strings=report["strings"], lang=report["lang"]
    )
    view["export"]["sha256"] = sha256
    rendered = _ENV.get_template("report.html").render(
        S=report["strings"],
        lang=report["lang"],
        dir=report["dir"],
        view=view,
        css=css if css is not None else stylesheet(),
        links=list(links or []),
    )
    return rendered.encode("utf-8")
