"""Inline SVG charts, drawn on the server (2026-12-06).

The markup is the chart: no library, no script, no request to anything, and nothing
added to the runtime requirements. A series arrives as labelled values and the
geometry is computed here, so a template never does arithmetic and a chart cannot
disagree with the table printed beside it.

Direction is a parameter rather than a stylesheet accident. In a right-to-left page
the labels sit on the right and the bars grow leftwards, so the chart reads the way
the sentence above it reads.
"""

from __future__ import annotations

from html import escape
from typing import Any, Sequence

#: The drawing surface. The viewBox scales to whatever width the page gives it.
WIDTH = 720
ROW_HEIGHT = 38
LABEL_WIDTH = 200
VALUE_WIDTH = 76
PAD = 14
BAR_HEIGHT = 18


def bar_chart(
    bars: Sequence[dict[str, Any]],
    *,
    aria_label: str,
    rtl: bool = False,
    key_attr: str | None = None,
) -> str:
    """One horizontal bar per row: label, bar, value, in reading order.

    ``bars`` is ``[{"label": str, "value": int}]``, already in the order they should
    be read. ``key_attr`` names an attribute to carry each row's own key: a series
    counted from a file whose vocabulary a reader should not see still has to be
    checkable, so the token travels in the markup and the label stays on the page. The longest bar fills the track and every other bar is drawn against it,
    so the picture is the same series as the numbers. An empty series returns an
    empty string: a caller that wants an empty state has to say so in words, which is
    the only honest way to draw nothing.
    """
    rows = list(bars)
    if not rows:
        return ""

    top = max(int(row["value"]) for row in rows) or 1
    track = WIDTH - 2 * PAD - LABEL_WIDTH - VALUE_WIDTH
    height = 2 * PAD + ROW_HEIGHT * len(rows)
    out = [
        '<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="%s" '
        'preserveAspectRatio="xMidYMid meet">' % (WIDTH, height, escape(aria_label, quote=True))
    ]
    for index, row in enumerate(rows):
        value = int(row["value"])
        if key_attr is not None and "key" in row:
            out.append(
                '<g %s="%s">' % (key_attr, escape(str(row["key"]), quote=True))
            )
        length = 0 if value <= 0 else max(2, round(track * value / top))
        top_of_row = PAD + index * ROW_HEIGHT
        middle = top_of_row + ROW_HEIGHT // 2 + 4
        bar_y = top_of_row + (ROW_HEIGHT - BAR_HEIGHT) // 2
        if rtl:
            label_x, label_anchor = WIDTH - PAD, "end"
            bar_x = WIDTH - PAD - LABEL_WIDTH - length
            value_x, value_anchor = PAD, "start"
        else:
            label_x, label_anchor = PAD, "start"
            bar_x = PAD + LABEL_WIDTH
            value_x, value_anchor = WIDTH - PAD, "end"
        out.append(
            '<text x="%d" y="%d" text-anchor="%s" class="chart-label">%s</text>'
            % (label_x, middle, label_anchor, escape(str(row["label"])))
        )
        out.append(
            '<rect x="%d" y="%d" width="%d" height="%d" rx="3" class="chart-bar"/>'
            % (bar_x, bar_y, length, BAR_HEIGHT)
        )
        out.append(
            '<text x="%d" y="%d" text-anchor="%s" class="chart-value">%d</text>'
            % (value_x, middle, value_anchor, value)
        )
        if key_attr is not None and "key" in row:
            out.append("</g>")
    out.append("</svg>")
    return "".join(out)
