"""Redraw the contact buttons under the card, in the card's own style.

Each button is a black tile with a thin dim rule along the top, the link's icon,
and one card-style row: the label in the link's colour, a colon, a dot leader and
the value. Run it after changing a button, then commit the SVGs::

    python -m card.buttons
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Final
from xml.etree.ElementTree import Element, SubElement, fromstring

from card.cli import configure_logging, parser, run
from card.config import BUTTONS_DIR, FONT_FILE, PALETTE
from card.files import display_path, write_text_atomic
from card.svg import serialize, stylesheet, svg_root, text_element
from card.text import EM_DASH, Span, Style, field, line_length

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence

WIDTH: Final = 320
HEIGHT: Final = 58
NARROW_HEIGHT: Final = 128
"""Taller tiles for narrow screens, where four buttons share a phone's width."""
NARROW_DIR: Final = "narrow"

FONT_SIZE: Final = 17
COLUMNS: Final = 25
"""Characters in each button's row."""
TEXT_X: Final = 46
TEXT_WIDTH: Final = 256
TEXT_DROP: Final = 6
"""How far the baseline sits below the middle of the tile."""
ICON_X: Final = 16
ICON_SIZE: Final = 20
RULE_WIDTH: Final = 1.5
DIVIDER_HEIGHT: Final = 26

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Button:
    """One contact button."""

    name: str
    """File name, without ``.svg``."""
    label: str
    value: str
    colour: str
    icon: str
    """SVG markup drawn in a 20 by 20 box, coloured with ``currentColor``."""


BUTTONS: Final = (
    Button(
        name="website",
        label="Website",
        value="mkloz.com",
        colour="#c9a043",
        icon='<g fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="9" r="8"/>'
        '<path d="M1 9h16M9 1c3 3 3 13 0 16M9 1c-3 3-3 13 0 16"/></g>',
    ),
    Button(
        name="email",
        label="Email",
        value="say hello",
        colour="#c27091",
        icon='<g fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round">'
        '<rect x="1" y="2" width="18" height="14" rx="2"/><path d="m2 4 8 6 8-6"/></g>',
    ),
    Button(
        name="linkedin",
        label="LinkedIn",
        value="mkloz",
        colour="#69a4bf",
        icon='<g fill="currentColor"><rect x="1" y="0" width="19" height="19" rx="3" fill="none" '
        'stroke="currentColor" stroke-width="1.8"/><circle cx="6" cy="6" r="1.5"/>'
        '<rect x="4.7" y="9" width="2.7" height="6"/>'
        '<path d="M10 9h2.6v1.1c1-1.5 4.6-1.7 4.6 2.5V15h-2.7v-2.2c0-1.8-2-1.7-2 0V15H10z"/></g>',
    ),
    Button(
        name="telegram",
        label="Telegram",
        value="@mkl0z",
        colour="#40a8c9",
        icon='<g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<circle cx="10" cy="10" r="9"/><path d="m5 10 11-5-3 11-3-4-3 2 1-4 5-3"/></g>',
    ),
)


def render_button(button: Button, *, height: int, last: bool, font: bytes) -> str:
    """Return one button as SVG, ``WIDTH`` by ``height`` with no fixed size.

    Every button but the ``last`` has a dim divider on its right-hand edge.

    Raises:
        ValueError: The label and value do not fit in one row.
    """
    row = field(button.label, (Span(button.value, Style.VALUE),), COLUMNS, bullet=False)
    if line_length(row) > COLUMNS:
        raise ValueError(
            f"{button.name}: the label and value are too long for {COLUMNS} characters"
        )
    middle = height / 2
    svg = svg_root(
        WIDTH, height, title=f"{button.label} {EM_DASH} {button.value}", fixed_size=False
    )
    colours = {Style.KEY: button.colour, Style.VALUE: PALETTE.value, Style.DIM: PALETTE.dim}
    SubElement(svg, "style").text = stylesheet(font=font, size=FONT_SIZE, colours=colours)
    SubElement(
        svg, "rect", {"width": str(WIDTH), "height": str(height), "fill": PALETTE.background}
    )
    SubElement(svg, "rect", {"width": str(WIDTH), "height": str(RULE_WIDTH), "fill": PALETTE.dim})
    if not last:
        divider = {
            "x": str(WIDTH - RULE_WIDTH),
            "y": str(middle - DIVIDER_HEIGHT / 2),
            "width": str(RULE_WIDTH),
            "height": str(DIVIDER_HEIGHT),
            "fill": PALETTE.dim,
        }
        SubElement(svg, "rect", divider)
    icon = SubElement(
        svg,
        "g",
        {"transform": f"translate({ICON_X} {middle - ICON_SIZE / 2})", "color": button.colour},
    )
    icon.append(_parse_icon(button.icon))
    svg.append(text_element(row, x=TEXT_X, y=middle + TEXT_DROP, fit=TEXT_WIDTH))
    return serialize(svg)


def _parse_icon(markup: str) -> Element:
    """Parse an icon's markup, which is written in this module, not read from outside."""
    return fromstring(markup)  # noqa: S314 - trusted constant, not untrusted input


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool; return the exit status."""
    arguments = parser("card.buttons", "Redraw the contact buttons under the profile card.")
    arguments.add_argument(
        "--out-dir",
        type=Path,
        default=BUTTONS_DIR,
        metavar="DIR",
        help="where to write the buttons (default: assets/contacts)",
    )
    args = arguments.parse_args(argv)
    configure_logging(verbose=args.verbose)
    return run(partial(_write_buttons, args))


def _write_buttons(args: argparse.Namespace) -> None:
    out_dir: Path = args.out_dir
    font = FONT_FILE.read_bytes()
    changed = 0
    for index, button in enumerate(BUTTONS):
        last = index == len(BUTTONS) - 1
        for folder, height in ((out_dir, HEIGHT), (out_dir / NARROW_DIR, NARROW_HEIGHT)):
            svg = render_button(button, height=height, last=last, font=font)
            if write_text_atomic(folder / f"{button.name}.svg", svg):
                changed += 1
    logger.info("Wrote %d of %d buttons in %s.", changed, len(BUTTONS) * 2, display_path(out_dir))


if __name__ == "__main__":
    raise SystemExit(main())
