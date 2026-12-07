"""Draw the profile card and the README footer's update stamp as SVG.

Elements are built with :mod:`xml.etree.ElementTree`, so every attribute and text
value is escaped. Tags carry no namespace prefix: the SVG namespace is declared
once, as the root's ``xmlns``, which keeps the markup as plain as hand-written SVG.
"""

from __future__ import annotations

import base64
import datetime as dt
import struct
from typing import TYPE_CHECKING, Final
from xml.etree.ElementTree import Element, SubElement, tostring

from card.config import (
    FONT_ADVANCE,
    FONT_FAMILY,
    LAYOUT,
    PALETTE,
    STAMP_COLOURS,
    STAMP_FONT_FAMILY,
    Palette,
    Theme,
)
from card.text import Line, Style, line_length

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

SVG_NAMESPACE: Final = "http://www.w3.org/2000/svg"
XML_SPACE: Final = "{http://www.w3.org/XML/1998/namespace}space"
"""ElementTree's name for ``xml:space``."""

# Each text block sits between the font's ascent and descent around its baselines.
ASCENT: Final = 0.75
DESCENT: Final = 0.25

_PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
_PNG_HEADER_END: Final = 24
_MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

# The update stamp: 24px tall with its baseline at 21px, which matches the line box
# and baseline of the <sub> text it sits beside in the README footer.
_STAMP_WIDTH: Final = 260
_STAMP_HEIGHT: Final = 24
_STAMP_BASELINE: Final = 21
_STAMP_FONT_SIZE: Final = 12


def render_card(
    lines: Sequence[Line], *, columns: int, title: str, portrait: bytes, font: bytes
) -> str:
    """Return the card: the portrait on the left, ``lines`` of text on the right.

    Args:
        lines: The text, one entry per row; an empty line leaves a blank row.
        columns: Characters per line. Lines this long or longer are stretched or
            squeezed to exactly the text column's width, so their ends line up.
        title: Accessible name of the image.
        portrait: A PNG whose brightness is used as a mask for the portrait, so
            white glyphs on black come out in the palette's portrait colour.
        font: The WOFF font to embed.
    """
    layout = LAYOUT
    block_top = layout.first_baseline - layout.font_size * ASCENT
    block_bottom = (
        layout.first_baseline + (len(lines) - 1) * layout.line_height + layout.font_size * DESCENT
    )
    # The portrait is as tall as the text and keeps its own proportions.
    pixels_wide, pixels_high = png_size(portrait)
    art_height = block_bottom - block_top
    art_width = art_height * pixels_wide / pixels_high
    text_x = layout.padding + art_width + layout.gap
    text_width = columns * FONT_ADVANCE * layout.font_size
    width = round(text_x + text_width + layout.padding)
    height = round(block_bottom + block_top)
    art = {
        "x": _number(layout.padding),
        "y": _number(block_top),
        "width": _number(art_width),
        "height": _number(art_height),
    }

    svg = svg_root(width, height, title=title)
    SubElement(svg, "style").text = stylesheet(
        font=font, size=layout.font_size, colours=style_colours(PALETTE)
    )
    defs = SubElement(svg, "defs")
    mask = SubElement(defs, "mask", {"id": "portrait", "maskUnits": "userSpaceOnUse", **art})
    image = {"href": data_uri("image/png", portrait), **art, "preserveAspectRatio": "none"}
    SubElement(mask, "image", image)
    SubElement(
        svg, "rect", {"width": str(width), "height": str(height), "fill": PALETTE.background}
    )
    SubElement(svg, "rect", {**art, "fill": PALETTE.portrait, "mask": "url(#portrait)"})
    for index, line in enumerate(lines):
        if line:
            baseline = layout.first_baseline + index * layout.line_height
            fit = text_width if line_length(line) >= columns else None
            svg.append(text_element(line, x=text_x, y=baseline, fit=fit))
    return serialize(svg)


def render_stamp(now: dt.datetime, theme: Theme) -> str:
    """Return the README footer's "Last update" image for one GitHub theme."""
    text = stamp_text(now)
    svg = svg_root(_STAMP_WIDTH, _STAMP_HEIGHT, title=text)
    label = SubElement(
        svg,
        "text",
        {
            "x": str(_STAMP_WIDTH),
            "y": str(_STAMP_BASELINE),
            "text-anchor": "end",
            "fill": STAMP_COLOURS[theme],
            "font-family": STAMP_FONT_FAMILY,
            "font-size": str(_STAMP_FONT_SIZE),
        },
    )
    label.text = text
    return serialize(svg)


def stamp_text(now: dt.datetime) -> str:
    """Return ``Last update: 7 Dec 2026, 00:23 UTC`` for ``now``, in English whatever the locale.

    Raises:
        ValueError: ``now`` has no time zone.
    """
    if now.tzinfo is None:
        raise ValueError("now must have a time zone")
    utc = now.astimezone(dt.UTC)
    return f"Last update: {utc.day} {_MONTHS[utc.month - 1]} {utc.year}, {utc:%H:%M} UTC"


def svg_root(width: int, height: int, *, title: str, fixed_size: bool = True) -> Element:
    """Return an ``<svg>`` element, ``width`` by ``height`` pixels, with a ``<title>``.

    Without ``fixed_size`` the image has no set size: it fills whatever width the
    page gives it and keeps its proportions.
    """
    attributes = {"xmlns": SVG_NAMESPACE}
    if fixed_size:
        attributes |= {"width": str(width), "height": str(height)}
    attributes |= {"viewBox": f"0 0 {width} {height}", "role": "img", "aria-label": title}
    svg = Element("svg", attributes)
    SubElement(svg, "title").text = title
    return svg


def stylesheet(*, font: bytes, size: int, colours: Mapping[Style, str]) -> str:
    """Return CSS that embeds ``font`` for all text and colours each :class:`Style`."""
    font_url = data_uri("font/woff", font)
    rules = [
        f'@font-face{{font-family:"CardMono";src:url("{font_url}") format("woff")}}',
        f"text{{font-family:{FONT_FAMILY};font-size:{size}px;fill:{PALETTE.text};white-space:pre}}",
        "".join(f".{style.value}{{fill:{colour}}}" for style, colour in colours.items()),
    ]
    return "\n".join(rules)


def style_colours(palette: Palette) -> dict[Style, str]:
    """Return the colour of each :class:`Style` in ``palette``."""
    return {
        Style.KEY: palette.key,
        Style.VALUE: palette.value,
        Style.DIM: palette.dim,
        Style.ADDED: palette.added,
        Style.REMOVED: palette.removed,
    }


def text_element(line: Line, *, x: float, y: float, fit: float | None = None) -> Element:
    """Return a ``<text>`` element holding ``line``, one ``<tspan>`` per styled span.

    With ``fit``, the spacing between characters is adjusted so the line is
    exactly ``fit`` pixels wide.
    """
    attributes = {"x": _number(x), "y": _number(y), XML_SPACE: "preserve"}
    if fit is not None:
        attributes |= {"textLength": _number(fit), "lengthAdjust": "spacing"}
    text = Element("text", attributes)
    previous: Element | None = None
    for span in line:
        if not span.text:
            continue
        if span.style is not None:
            previous = SubElement(text, "tspan", {"class": span.style.value})
            previous.text = span.text
        elif previous is None:
            text.text = (text.text or "") + span.text
        else:
            previous.tail = (previous.tail or "") + span.text
    return text


def serialize(svg: Element) -> str:
    """Return ``svg`` as text, starting each of the root's children on a new line.

    One element per line means a day's change to the card shows in a diff as just
    the rows that changed. Whitespace between elements has no effect on the image.
    """
    svg.text = "\n"
    for child in svg:
        child.tail = "\n"
    return tostring(svg, encoding="unicode") + "\n"


def data_uri(media_type: str, data: bytes) -> str:
    """Return ``data`` as a base64 ``data:`` URI."""
    return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"


def png_size(data: bytes) -> tuple[int, int]:
    """Return the width and height, in pixels, of the PNG image in ``data``.

    Raises:
        ValueError: ``data`` is not a PNG image, or the image is empty.
    """
    if len(data) < _PNG_HEADER_END or not data.startswith(_PNG_SIGNATURE) or data[12:16] != b"IHDR":
        raise ValueError("not a PNG image")
    width, height = struct.unpack(">II", data[16:_PNG_HEADER_END])
    if not width or not height:
        raise ValueError("the PNG image is empty")
    return width, height


def _number(value: float) -> str:
    """Format a coordinate: whole numbers as they are, others to two decimal places."""
    return str(value) if isinstance(value, int) else f"{value:.2f}"
