#!/usr/bin/env python3
"""Redraw the contact buttons in assets/contacts/ in the profile card's style:
black, the card's embedded font, each link's own colour for its icon and label,
a dot leader and cream value like the card's rows, and thin dim dividers instead
of solid colour blocks.

Run it after changing a link's text, then commit the SVGs:

  python card/make_buttons.py

Standard library only.
"""

import base64
from pathlib import Path

CARD = Path(__file__).resolve().parent
OUT = CARD.parent / "assets" / "contacts"

CREAM, DIM, BG = "#f2ede4", "#5f5b54", "#000000"
TOP_RULE = True          # a dim line along the top, like the card's section rules

# name, label, value, colour (tints of the original button colours), icon (drawn at 20 x 20)
BUTTONS = [
    ("website", "Website", "mkloz.com", "#c9a043",
     '<g fill="none" stroke="{c}" stroke-width="1.8"><circle cx="9" cy="9" r="8"/>'
     '<path d="M1 9h16M9 1c3 3 3 13 0 16M9 1c-3 3-3 13 0 16"/></g>'),
    ("email", "Email", "say hello", "#c27091",
     '<g fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round">'
     '<rect x="1" y="2" width="18" height="14" rx="2"/><path d="m2 4 8 6 8-6"/></g>'),
    ("linkedin", "LinkedIn", "mkloz", "#69a4bf",
     '<g fill="{c}"><rect x="1" y="0" width="19" height="19" rx="3" fill="none" stroke="{c}" '
     'stroke-width="1.8"/><circle cx="6" cy="6" r="1.5"/><rect x="4.7" y="9" width="2.7" height="6"/>'
     '<path d="M10 9h2.6v1.1c1-1.5 4.6-1.7 4.6 2.5V15h-2.7v-2.2c0-1.8-2-1.7-2 0V15H10z"/></g>'),
    ("telegram", "Telegram", "@mkl0z", "#40a8c9",
     '<g fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"><circle cx="10" cy="10" r="9"/>'
     '<path d="m5 10 11-5-3 11-3-4-3 2 1-4 5-3"/></g>'),
]


def leader(n: int) -> str:
    """Dot leader exactly n characters long, as on the card: ' ...... '."""
    return " " * n if n <= 2 else " " + "." * (n - 2) + " "


def button(label: str, value: str, colour: str, icon: str, height: int, last: bool, font: str) -> str:
    mid = height / 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 {height}" role="img">',
        f"<title>{label} — {value}</title>",
        "<style>@font-face{font-family:\"CardMono\";"
        f'src:url("data:font/woff;base64,{font}") format("woff")}}'
        'text{font-family:"CardMono","DejaVu Sans Mono",Consolas,Menlo,monospace;font-size:17px}</style>',
        f'<rect width="320" height="{height}" fill="{BG}"/>',
    ]
    if TOP_RULE:
        parts.append(f'<rect width="320" height="1.5" fill="{DIM}"/>')
    if not last:
        parts.append(f'<rect x="318.5" y="{mid - 13}" width="1.5" height="26" fill="{DIM}"/>')
    parts += [
        f'<g transform="translate(16 {mid - 10})">{icon.format(c=colour)}</g>',
        # one card-style row: label, colon, dot leader, value; 25 characters wide
        f'<text x="46" y="{mid + 6}" xml:space="preserve" textLength="256" lengthAdjust="spacing">'
        f'<tspan fill="{colour}">{label}</tspan><tspan fill="{CREAM}">:</tspan>'
        f'<tspan fill="{DIM}">{leader(25 - len(label) - 1 - len(value))}</tspan>'
        f'<tspan fill="{CREAM}">{value}</tspan></text>',
        "</svg>",
    ]
    return "".join(parts)


def main() -> None:
    font = base64.b64encode((CARD / "font" / "CardMono.woff").read_bytes()).decode()
    for i, (name, label, value, colour, icon) in enumerate(BUTTONS):
        last = i == len(BUTTONS) - 1
        (OUT / f"{name}.svg").write_text(button(label, value, colour, icon, 58, last, font) + "\n")
        (OUT / "narrow" / f"{name}.svg").write_text(button(label, value, colour, icon, 128, last, font) + "\n")
    print(f"wrote {len(BUTTONS) * 2} buttons in {OUT}")


if __name__ == "__main__":
    main()
