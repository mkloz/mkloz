from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from card.buttons import (
    BUTTONS,
    COLUMNS,
    HEIGHT,
    NARROW_DIR,
    NARROW_HEIGHT,
    WIDTH,
    Button,
    main,
    render_button,
)
from card.config import BUTTONS_DIR, PALETTE
from card.tests.helpers import SVG, parse_svg, text_content

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("button", BUTTONS, ids=lambda button: button.name)
def test_each_row_fills_the_button(button: Button, font: bytes) -> None:
    root = parse_svg(render_button(button, height=HEIGHT, last=False, font=font))

    row = root.find(f"{SVG}text")
    assert row is not None
    text = text_content(row)
    assert len(text) == COLUMNS
    assert text.startswith(f"{button.label}: ")
    assert text.endswith(f" {button.value}")
    assert row.get("textLength") == "256"


def test_button_layout(font: bytes) -> None:
    root = parse_svg(render_button(BUTTONS[0], height=NARROW_HEIGHT, last=False, font=font))

    assert "width" not in root.attrib
    assert root.get("viewBox") == f"0 0 {WIDTH} {NARROW_HEIGHT}"
    assert root.findtext(f"{SVG}title") == "Website \N{EM DASH} mkloz.com"
    rects = root.findall(f"{SVG}rect")
    assert [rect.get("fill") for rect in rects] == [PALETTE.background, PALETTE.dim, PALETTE.dim]
    icon = root.find(f"{SVG}g")
    assert icon is not None
    assert icon.get("color") == BUTTONS[0].colour
    assert icon.get("transform") == f"translate(16 {NARROW_HEIGHT / 2 - 10})"
    css = root.findtext(f"{SVG}style") or ""
    assert f".key{{fill:{BUTTONS[0].colour}}}" in css


def test_the_last_button_has_no_divider(font: bytes) -> None:
    root = parse_svg(render_button(BUTTONS[-1], height=HEIGHT, last=True, font=font))

    assert len(root.findall(f"{SVG}rect")) == 2


def test_a_row_that_does_not_fit_is_refused(font: bytes) -> None:
    button = Button("long", "Mastodon", "@someone@example.social", "#ffffff", "<g/>")

    with pytest.raises(ValueError, match="too long"):
        render_button(button, height=HEIGHT, last=False, font=font)


@pytest.mark.parametrize("button", BUTTONS, ids=lambda button: button.name)
def test_the_committed_buttons_are_up_to_date(button: Button, font: bytes) -> None:
    last = button is BUTTONS[-1]
    for folder, height in ((BUTTONS_DIR, HEIGHT), (BUTTONS_DIR / NARROW_DIR, NARROW_HEIGHT)):
        committed = (folder / f"{button.name}.svg").read_text(encoding="utf-8")
        assert committed == render_button(button, height=height, last=last, font=font), (
            "run python -m card.buttons and commit the result"
        )


def test_main_writes_every_button(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    assert main(["--out-dir", str(tmp_path)]) == 0
    assert main(["--out-dir", str(tmp_path)]) == 0

    assert sorted(path.name for path in tmp_path.glob("*.svg")) == sorted(
        f"{button.name}.svg" for button in BUTTONS
    )
    assert len(list((tmp_path / NARROW_DIR).glob("*.svg"))) == len(BUTTONS)
    assert "Wrote 8 of 8 buttons" in caplog.text
    assert "Wrote 0 of 8 buttons" in caplog.text
