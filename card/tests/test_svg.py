from __future__ import annotations

import datetime as dt
import struct
from typing import TYPE_CHECKING

import pytest

from card.config import PALETTE, STAMP_COLOURS, THEMES
from card.svg import png_size, render_card, render_stamp, stamp_text
from card.tests.helpers import SVG, make_png, parse_svg, text_content
from card.text import Span, Style, build_lines

if TYPE_CHECKING:
    from card.config import Theme
    from card.content import Profile
    from card.stats import Stats
    from card.text import Line

TODAY = dt.date(2026, 12, 7)


def card(profile: Profile, stats: Stats, font: bytes, portrait: bytes) -> str:
    lines = build_lines(profile, stats, TODAY)
    return render_card(lines, columns=profile.width, title="Card", portrait=portrait, font=font)


def test_png_size() -> None:
    assert png_size(make_png(7, 3)) == (7, 3)


@pytest.mark.parametrize(
    "data",
    [b"", b"GIF89a" + bytes(30), make_png(2, 2)[:20]],
    ids=["empty", "gif", "truncated"],
)
def test_png_size_rejects_other_data(data: bytes) -> None:
    with pytest.raises(ValueError, match="not a PNG image"):
        png_size(data)


def test_png_size_rejects_an_empty_image() -> None:
    data = bytearray(make_png(2, 2))
    data[16:20] = struct.pack(">I", 0)

    with pytest.raises(ValueError, match="empty"):
        png_size(bytes(data))


def test_card_size_follows_the_text_and_the_portrait(
    profile: Profile, stats: Stats, font: bytes, portrait: bytes
) -> None:
    root = parse_svg(card(profile, stats, font, portrait))

    # 14 rows of text: 18px above the first baseline's ascent, 4px below the last.
    assert root.get("height") == str(30 + 13 * 20 + 4 + 18)
    assert root.get("viewBox") == f"0 0 {root.get('width')} {root.get('height')}"
    assert root.get("role") == "img"
    assert root.findtext(f"{SVG}title") == "Card"


def test_card_background_covers_the_whole_image(
    profile: Profile, stats: Stats, font: bytes, portrait: bytes
) -> None:
    root = parse_svg(card(profile, stats, font, portrait))

    background = root.find(f"{SVG}rect")
    assert background is not None
    assert background.get("width") == root.get("width")
    assert background.get("height") == root.get("height")
    assert background.get("fill") == PALETTE.background
    assert "x" not in background.attrib


def test_card_text_matches_the_lines(
    profile: Profile, stats: Stats, font: bytes, portrait: bytes
) -> None:
    lines = [line for line in build_lines(profile, stats, TODAY) if line]
    root = parse_svg(card(profile, stats, font, portrait))

    rows = root.findall(f"{SVG}text")
    assert [text_content(row) for row in rows] == ["".join(s.text for s in line) for line in lines]
    assert {row.get("{http://www.w3.org/XML/1998/namespace}space") for row in rows} == {"preserve"}
    # Every full-width line is fitted to the column, so the right-hand edge is straight;
    # the one-character "." spacer is left alone.
    fitted = {text_content(row): row.get("textLength") for row in rows}
    assert fitted.pop(".") is None
    assert set(fitted.values()) == {"616.50"}
    classes = {span.get("class") for span in root.iter(f"{SVG}tspan")}
    assert classes == {style.value for style in Style}


def test_card_styles_every_class_and_embeds_the_font(
    profile: Profile, stats: Stats, font: bytes, portrait: bytes
) -> None:
    root = parse_svg(card(profile, stats, font, portrait))

    css = root.findtext(f"{SVG}style") or ""
    assert 'src:url("data:font/woff;base64,' in css
    for style, colour in [(Style.KEY, PALETTE.key), (Style.DIM, PALETTE.dim)]:
        assert f".{style.value}{{fill:{colour}}}" in css


def test_short_lines_are_not_stretched(font: bytes, portrait: bytes) -> None:
    lines: list[Line] = [(Span("a" * 10),), (Span("b" * 4),), (), (Span("c" * 12),)]

    root = parse_svg(render_card(lines, columns=10, title="t", portrait=portrait, font=font))

    rows = root.findall(f"{SVG}text")
    assert [row.get("y") for row in rows] == ["30", "50", "90"]
    assert [row.get("textLength") is not None for row in rows] == [True, False, True]


def test_card_escapes_text(font: bytes, portrait: bytes) -> None:
    hostile = '<b> & "quotes"'
    lines: list[Line] = [(Span(hostile, Style.VALUE), Span(" & <i>"))]

    text = render_card(lines, columns=40, title=hostile, portrait=portrait, font=font)

    root = parse_svg(text)
    assert root.get("aria-label") == hostile
    assert text_content(root.findall(f"{SVG}text")[0]) == hostile + " & <i>"


def test_card_puts_each_element_on_its_own_line(
    profile: Profile, stats: Stats, font: bytes, portrait: bytes
) -> None:
    text = card(profile, stats, font, portrait)

    assert text.endswith("</svg>\n")
    assert sum(line.startswith("<text ") for line in text.splitlines()) == 12


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (dt.datetime(2026, 12, 7, 0, 23, tzinfo=dt.UTC), "Last update: 7 Dec 2026, 00:23 UTC"),
        (
            dt.datetime(2026, 1, 1, 0, 30, tzinfo=dt.timezone(dt.timedelta(hours=1))),
            "Last update: 31 Dec 2025, 23:30 UTC",
        ),
    ],
)
def test_stamp_text_is_in_utc(now: dt.datetime, expected: str) -> None:
    assert stamp_text(now) == expected


def test_stamp_text_names_every_month_in_english() -> None:
    months = [stamp_text(dt.datetime(2026, m, 1, tzinfo=dt.UTC)).split()[3] for m in range(1, 13)]

    expected = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    assert months == expected


def test_stamp_text_needs_a_time_zone() -> None:
    with pytest.raises(ValueError, match="time zone"):
        stamp_text(dt.datetime(2026, 12, 7, 0, 23))  # noqa: DTZ001 - naive on purpose


@pytest.mark.parametrize("theme", THEMES)
def test_stamp(theme: Theme) -> None:
    now = dt.datetime(2026, 12, 7, 0, 23, tzinfo=dt.UTC)

    root = parse_svg(render_stamp(now, theme))

    label = root.find(f"{SVG}text")
    assert label is not None
    assert (root.get("width"), root.get("height")) == ("260", "24")
    assert (label.get("x"), label.get("y"), label.get("text-anchor")) == ("260", "21", "end")
    assert label.get("fill") == STAMP_COLOURS[theme]
    assert label.text == "Last update: 7 Dec 2026, 00:23 UTC"
    assert '"Segoe UI"' in (label.get("font-family") or "")
