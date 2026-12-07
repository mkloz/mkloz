#!/usr/bin/env python3
"""Build profile-card.svg for the GitHub profile README, plus the small
"Last update" images (light and dark) shown on the right of the README footer.

One black card is shown in both GitHub themes. Reads card/profile.toml (the words),
card/portrait.png (the portrait, white on black) and card/cache/stats.json
(numbers from card/stats.py; optional).
Standard library only. Needs Python 3.11+ (tomllib).
"""

from __future__ import annotations

import base64
import calendar
import datetime as dt
import json
import struct
import sys
import tomllib
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

CARD = Path(__file__).resolve().parent
ROOT = CARD.parent

# Layout follows the card this is modelled on; colours match the contact buttons under
# it: cream text, mustard keys, teal and plum for lines added and removed, square
# corners, no outline. The card is black, like the portrait picture's background.
THEME = {"bg": "#000000", "portrait": "#f2ede4", "radius": 0, "border": None,
         "text": "#f2ede4", "key": "#c9a043", "value": "#f2ede4",
         "cc": "#5f5b54", "add": "#40a8c9", "del": "#c27091"}
OUTPUT = "profile-card.svg"

FONT_SIZE = 16          # px, right-hand text
LINE = 20               # px from one baseline to the next
ADVANCE = 1233 / 2048   # width of one character of the embedded font, in em
PAD = 16                # outer padding, left and right
GAP = 26                # space between the portrait and the text
TOP = 30                # baseline of the first line

Span = tuple[str, "str | None"]


# ---------- text helpers ----------

def length(spans: list[Span]) -> int:
    return sum(len(text) for text, _ in spans)


def leader(n: int) -> str:
    """Dot leader exactly n characters long: ' ...... '."""
    if n <= 0:
        return ""
    if n <= 2:
        return " " * n
    return " " + "." * (n - 2) + " "


def field(key: str, value: list[Span], width: int, lead: str = ". ") -> list[Span]:
    """'. Key: ........ value', padded with dots to exactly `width` characters."""
    used = len(lead) + len(key) + 1 + length(value)
    if used + 1 > width:
        print(f"warning: '{key}' is {used + 1 - width} character(s) too long for width {width}",
              file=sys.stderr)
    spans: list[Span] = [(lead, "cc")] if lead else []
    return spans + [(key, "key"), (":", None), (leader(width - used), "cc")] + value


def rule(title: str, width: int) -> list[Span]:
    """Header or section line in the original style: 'title -———…-—-'."""
    n = width - len(title) - 2 - 3
    return [(title, None), (" -" + "—" * n + "-—-", "cc")]


def num(n) -> str:
    return f"{n:,}" if isinstance(n, int) else "—"


def add_months(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def uptime(born: dt.date, today: dt.date) -> str:
    months = (today.year - born.year) * 12 + today.month - born.month
    if add_months(born, months) > today:
        months -= 1
    days = (today - add_months(born, months)).days
    years, months = divmod(months, 12)

    def unit(n: int, word: str) -> str:
        return f"{n} {word}{'' if n == 1 else 's'}"

    text = f"{unit(years, 'year')}, {unit(months, 'month')}, {unit(days, 'day')}"
    if (today.month, today.day) == (born.month, born.day):
        text += " 🎂"
    return text


# ---------- content ----------

def build_lines(profile: dict, stats: dict, today: dt.date) -> list[list[Span]]:
    w = profile["width"]
    up = uptime(profile["birthday"], today)
    lines: list[list[Span]] = [rule(profile["user"], w)]

    for row in profile["info"]:
        if not row:
            lines.append([(".", "cc")])
            continue
        key, value = row
        lines.append(field(key, [(value.replace("{uptime}", up), "value")], w))

    lines.append([])
    lines.append(rule("- Contact", w))
    for key, value in profile["contact"]:
        lines.append(field(key, [(value, "value")], w))

    lines.append([])
    lines.append(rule("- GitHub Stats", w))
    left_w = (w - 3) * 61 // 100          # 37 of 64: where the " | " sits
    right_w = w - left_w - 3

    repos = [(num(stats.get("repos")), "value"), (" {", None), ("Contributed", "key"),
             (": ", None), (num(stats.get("contributed")), "value"), ("}", None)]
    lines.append(field("Repos", repos, left_w) + [(" | ", None)]
                 + field("Stars", [(num(stats.get("stars")), "value")], right_w, lead=""))
    lines.append(field("Commits", [(num(stats.get("commits")), "value")], left_w) + [(" | ", None)]
                 + field("Followers", [(num(stats.get("followers")), "value")], right_w, lead=""))

    add, rem = stats.get("loc_add"), stats.get("loc_del")
    net = add - rem if isinstance(add, int) and isinstance(rem, int) else None
    loc = [(num(net), "value"), (" ( ", None), (num(add) + "++", "add"), (", ", None),
           (num(rem) + "--", "del"), (" )", None)]
    lines.append(field("Lines of Code on GitHub", loc, w))
    return lines


# ---------- SVG ----------

def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("expected a PNG file")
    return struct.unpack(">II", data[16:24])


def data_uri(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode()


def render(theme: dict, lines: list[list[Span]], width_chars: int, font_b64: str,
           portrait: bytes, title: str) -> str:
    n = len(lines)
    block_top = TOP - FONT_SIZE * 0.75
    block_bottom = TOP + (n - 1) * LINE + FONT_SIZE * 0.25

    # The portrait is as tall as the text block and keeps its own proportions.
    pw, ph = png_size(portrait)
    art_h = block_bottom - block_top
    art_w = art_h * pw / ph
    art = f'x="{PAD}" y="{block_top:.2f}" width="{art_w:.2f}" height="{art_h:.2f}"'

    text_x = PAD + art_w + GAP
    text_w = width_chars * ADVANCE * FONT_SIZE
    width = round(text_x + text_w + PAD)
    height = round(block_bottom + block_top)

    defs = [
        # portrait.png is white glyphs on black, used as a mask so it can take any colour
        f'<mask id="portrait" maskUnits="userSpaceOnUse" {art}>'
        f'<image href="{data_uri(portrait)}" {art} preserveAspectRatio="none"/></mask>',
    ]
    r, edge = theme.get("radius", 15), theme.get("border")
    stroke = f' stroke="{edge}" stroke-width="2"' if edge else ""
    layers = [f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="{r}" '
              f'fill="{theme["bg"]}"{stroke}/>',
              f'<rect {art} fill="{theme["portrait"]}" mask="url(#portrait)"/>']

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        f"<title>{escape(title)}</title>",
        "<style>",
        '@font-face{font-family:"CardMono";'
        f'src:url("data:font/woff;base64,{font_b64}") format("woff");}}',
        'text{font-family:"CardMono","DejaVu Sans Mono",Consolas,Menlo,monospace;'
        f'font-size:{FONT_SIZE}px;fill:{theme["text"]};white-space:pre}}',
        f'.key{{fill:{theme["key"]}}}.value{{fill:{theme["value"]}}}.cc{{fill:{theme["cc"]}}}'
        f'.add{{fill:{theme["add"]}}}.del{{fill:{theme["del"]}}}',
        "</style>",
        "<defs>", *defs, "</defs>",
        *layers,
    ]

    for i, spans in enumerate(lines):
        if not spans:
            continue
        y = TOP + i * LINE
        fit = (f' textLength="{text_w:.2f}" lengthAdjust="spacing"'
               if length(spans) == width_chars else "")
        body = "".join(f'<tspan class="{cls}">{escape(t)}</tspan>' if cls else escape(t)
                       for t, cls in spans if t)
        out.append(f'<text x="{text_x:.2f}" y="{y}" xml:space="preserve"{fit}>{body}</text>')

    out.append("</svg>")
    return "\n".join(out) + "\n"


# GitHub can't put text at both ends of one line, so the README footer keeps its text
# on the left and floats this little image on the right. It uses GitHub's own font
# stack and text colour, in one version per GitHub theme.
STAMP_COLOURS = {"light": "#1f2328", "dark": "#f0f6fc"}
STAMP_FONT = '-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif'


def write_last_update(now: dt.datetime) -> None:
    text = f"Last update: {now.day} {now:%b %Y, %H:%M} UTC"
    for theme, colour in STAMP_COLOURS.items():
        # 24px tall with the baseline at 21px: the same line box and baseline as the
        # <sub> text on the left of the footer, so the two line up.
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="260" height="24" viewBox="0 0 260 24" '
               f'role="img" aria-label="{text}"><title>{text}</title>'
               f'<text x="260" y="21" text-anchor="end" fill="{colour}" '
               f"font-family='{STAMP_FONT}' font-size=\"12\">{text}</text></svg>\n")
        (CARD / f"last-update-{theme}.svg").write_text(svg, encoding="utf-8")
    print(f"wrote {text}")


def main() -> None:
    profile = tomllib.loads((CARD / "profile.toml").read_text(encoding="utf-8"))
    portrait = (CARD / "portrait.png").read_bytes()
    stats_file = CARD / "cache" / "stats.json"
    stats = json.loads(stats_file.read_text()) if stats_file.exists() else {}
    font_b64 = base64.b64encode((CARD / "font" / "CardMono.woff").read_bytes()).decode()

    today = dt.datetime.now(ZoneInfo(profile.get("timezone", "Europe/London"))).date()
    lines = build_lines(profile, stats, today)
    title = f"{profile['user']}: GitHub profile card"

    svg = render(THEME, lines, profile["width"], font_b64, portrait, title)
    (ROOT / OUTPUT).write_text(svg, encoding="utf-8")
    print(f"wrote {OUTPUT}")
    write_last_update(dt.datetime.now(dt.timezone.utc))


if __name__ == "__main__":
    main()
