from __future__ import annotations

import dataclasses
import datetime as dt
import logging
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

from card.build import build, main, read_portrait
from card.content import Row
from card.errors import CardError
from card.tests.helpers import SVG, make_png, parse_svg, text_content

if TYPE_CHECKING:
    from pathlib import Path

    from card.content import Profile
    from card.stats import Stats

NOW = dt.datetime(2026, 12, 7, 0, 23, tzinfo=dt.UTC)
CAKE = "\N{BIRTHDAY CAKE}"


def card_text(svg: str) -> str:
    return "\n".join(text_content(row) for row in parse_svg(svg).iter(f"{SVG}text"))


def test_builds_the_card_and_both_stamps(
    profile: Profile, stats: Stats, portrait: bytes, font: bytes
) -> None:
    outputs = build(profile, stats, now=NOW, portrait=portrait, font=font)

    assert "22 years, 0 months, 16 days" in card_text(outputs.card)
    assert set(outputs.stamps) == {"light", "dark"}
    for stamp in outputs.stamps.values():
        assert "Last update: 7 Dec 2026, 00:23 UTC" in stamp


def test_the_same_moment_builds_the_same_card(
    profile: Profile, stats: Stats, portrait: bytes, font: bytes
) -> None:
    first = build(profile, stats, now=NOW, portrait=portrait, font=font)
    second = build(profile, stats, now=NOW, portrait=portrait, font=font)

    assert first == second


@pytest.mark.parametrize(
    ("timezone", "birthday_today"),
    [("Europe/London", True), ("America/New_York", False), ("Asia/Tokyo", True)],
)
def test_uptime_uses_the_date_in_the_profile_time_zone(
    profile: Profile,
    stats: Stats,
    portrait: bytes,
    font: bytes,
    timezone: str,
    birthday_today: bool,
) -> None:
    # 00:30 UTC on 21 November: still the 20th in New York.
    now = dt.datetime(2026, 11, 21, 0, 30, tzinfo=dt.UTC)
    local = dataclasses.replace(profile, timezone=ZoneInfo(timezone))

    outputs = build(local, stats, now=now, portrait=portrait, font=font)

    assert (CAKE in card_text(outputs.card)) is birthday_today


def test_warns_about_lines_that_are_too_wide(
    profile: Profile,
    stats: Stats,
    portrait: bytes,
    font: bytes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    long_row = Row("Languages.Spoken", "English, Ukrainian, Russian, Polish, German, French")
    wide = dataclasses.replace(profile, info=(*profile.info, long_row))

    build(wide, stats, now=NOW, portrait=portrait, font=font)

    assert "Line 6 of the card is 7 character(s) wider than 64" in caplog.text


def test_main_writes_the_images(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    assert main(["--now", "2026-12-07T00:23:00Z", "--out-dir", str(tmp_path)]) == 0

    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["last-update-dark.svg", "last-update-light.svg", "profile-card.svg"]
    for path in tmp_path.iterdir():
        assert parse_svg(path.read_text(encoding="utf-8")).tag == f"{SVG}svg"
    assert caplog.text.count("Wrote ") == 3

    caplog.clear()
    assert main(["--now", "2026-12-07T00:23:00Z", "--out-dir", str(tmp_path)]) == 0
    assert caplog.text.count("Unchanged: ") == 3


@pytest.mark.parametrize("value", ["2026-12-07T00:23:00", "yesterday"])
def test_main_rejects_a_time_without_a_zone(value: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--now", value])

    assert exit_info.value.code == 2
    assert "--now" in capsys.readouterr().err


def test_read_portrait(tmp_path: Path) -> None:
    path = tmp_path / "portrait.png"
    path.write_bytes(make_png(3, 3))
    assert read_portrait(path) == make_png(3, 3)

    path.write_bytes(b"not a picture")
    with pytest.raises(CardError, match=r"portrait\.png: not a PNG image"):
        read_portrait(path)

    with pytest.raises(CardError, match="does not exist"):
        read_portrait(tmp_path / "missing.png")
