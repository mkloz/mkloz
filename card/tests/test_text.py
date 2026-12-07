from __future__ import annotations

import dataclasses
import datetime as dt
from typing import TYPE_CHECKING

import pytest

from card.config import PROFILE_FILE
from card.content import load_profile
from card.text import (
    COLUMN_SEPARATOR,
    Age,
    Line,
    Span,
    Style,
    age,
    build_lines,
    field,
    leader,
    line_length,
    rule,
    uptime,
)

if TYPE_CHECKING:
    from card.content import Profile
    from card.stats import Stats

TODAY = dt.date(2026, 12, 7)


def plain(line: Line) -> str:
    return "".join(span.text for span in line)


def widths(lines: list[Line]) -> set[int]:
    """Return the widths of the lines other than blank rows and "." spacers."""
    return {line_length(line) for line in lines if plain(line) not in {"", "."}}


@pytest.mark.parametrize(
    ("width", "expected"),
    [(-3, ""), (0, ""), (1, " "), (2, "  "), (3, " . "), (6, " .... ")],
)
def test_leader(width: int, expected: str) -> None:
    assert leader(width) == expected


def test_field_pads_to_the_width() -> None:
    line = field("Host", (Span("Manchester, UK", Style.VALUE),), 30)

    assert plain(line) == ". Host: ....... Manchester, UK"
    assert line_length(line) == 30
    assert [span.style for span in line] == [Style.DIM, Style.KEY, None, Style.DIM, Style.VALUE]


def test_field_without_a_bullet() -> None:
    line = field("Stars", (Span("10", Style.VALUE),), 12, bullet=False)

    assert plain(line) == "Stars: .. 10"


def test_a_field_that_is_too_long_keeps_one_space() -> None:
    line = field("Key", (Span("a long value", Style.VALUE),), 10)

    assert plain(line) == ". Key: a long value"


def test_rule_fills_the_width() -> None:
    line = rule("- Contact", 30)

    assert plain(line) == "- Contact -" + "\N{EM DASH}" * 16 + "-\N{EM DASH}-"
    assert line_length(line) == 30


@pytest.mark.parametrize(
    ("birthday", "today", "expected", "text"),
    [
        (
            dt.date(2004, 11, 21),
            dt.date(2026, 12, 7),
            Age(22, 0, 16),
            "22 years, 0 months, 16 days",
        ),
        (
            dt.date(2004, 11, 21),
            dt.date(2026, 11, 21),
            Age(22, 0, 0),
            "22 years, 0 months, 0 days \N{BIRTHDAY CAKE}",
        ),
        (dt.date(2004, 11, 21), dt.date(2005, 12, 22), Age(1, 1, 1), "1 year, 1 month, 1 day"),
        (dt.date(2004, 11, 21), dt.date(2026, 11, 20), Age(21, 11, 30), None),
        # A month from 31 January is up on the last day of February...
        (dt.date(2005, 1, 31), dt.date(2005, 2, 28), Age(0, 1, 0), None),
        (dt.date(2004, 1, 31), dt.date(2004, 2, 29), Age(0, 1, 0), None),
        (dt.date(2005, 1, 31), dt.date(2005, 3, 1), Age(0, 1, 1), None),
        # ...and a 29 February birthday falls on 28 February in other years.
        (
            dt.date(2004, 2, 29),
            dt.date(2005, 2, 28),
            Age(1, 0, 0),
            "1 year, 0 months, 0 days \N{BIRTHDAY CAKE}",
        ),
        (dt.date(2004, 2, 29), dt.date(2005, 3, 1), Age(1, 0, 1), "1 year, 0 months, 1 day"),
    ],
)
def test_age_and_uptime(birthday: dt.date, today: dt.date, expected: Age, text: str | None) -> None:
    assert age(birthday, today) == expected
    if text is not None:
        assert uptime(birthday, today) == text


def test_age_before_the_birthday() -> None:
    with pytest.raises(ValueError, match="before the birthday"):
        age(dt.date(2004, 11, 21), dt.date(2004, 11, 20))


def test_every_line_is_the_profile_width(profile: Profile, stats: Stats) -> None:
    lines = build_lines(profile, stats, TODAY)

    assert widths(lines) == {profile.width}


def test_the_layout_from_top_to_bottom(profile: Profile, stats: Stats) -> None:
    lines = [plain(line) for line in build_lines(profile, stats, TODAY)]

    assert lines[0].startswith("tester@host -\N{EM DASH}")
    assert lines[1].startswith(". Kernel: ...")
    assert lines[2].endswith(" 22 years, 0 months, 16 days")
    assert lines[3] == "."
    assert lines[5] == ""
    assert lines[6].startswith("- Contact -")
    assert lines[7].endswith(" tester@example.com")
    assert lines[9] == ""
    assert lines[10].startswith("- GitHub Stats -")
    assert lines[11].startswith(". Repos: ")
    assert " 17 {Contributed: 25} | Stars: " in lines[11]
    assert lines[11].endswith(" 10")
    assert lines[12].startswith(". Commits: ")
    assert lines[12].endswith(" 652 | Followers: .......... 18")
    assert lines[13].endswith(":  1,679,272 ( 2,230,764++, 551,492-- )")


def test_the_stats_columns_line_up(profile: Profile, stats: Stats) -> None:
    lines = [plain(line) for line in build_lines(profile, stats, TODAY)]

    columns = {line.index(COLUMN_SEPARATOR) for line in lines[11:13]}
    assert len(columns) == 1


def test_lines_of_code_are_coloured(profile: Profile, stats: Stats) -> None:
    last = build_lines(profile, stats, TODAY)[-1]

    styled = {span.text: span.style for span in last}
    assert styled["2,230,764++"] is Style.ADDED
    assert styled["551,492--"] is Style.REMOVED


def test_dashes_until_the_stats_are_fetched(profile: Profile) -> None:
    lines = build_lines(profile, None, TODAY)

    assert widths(lines) == {profile.width}
    assert plain(lines[-1]).endswith(" \N{EM DASH} ( \N{EM DASH}++, \N{EM DASH}-- )")


def test_the_real_profile_fits_its_width(stats: Stats) -> None:
    profile = load_profile(PROFILE_FILE)

    lines = build_lines(profile, stats, TODAY)

    assert widths(lines) == {profile.width}


def test_big_line_counts_drop_the_spaces_in_the_brackets(profile: Profile, stats: Stats) -> None:
    bigger = dataclasses.replace(stats, lines_removed=1_051_492)

    last = plain(build_lines(profile, bigger, TODAY)[-1])

    assert last.endswith(":  1,179,272 (2,230,764++, 1,051,492--)")
    assert len(last) == profile.width


def test_numbers_too_big_for_the_row_overflow_it(profile: Profile, stats: Stats) -> None:
    huge = dataclasses.replace(stats, lines_added=123_456_789_000, lines_removed=1)

    last = plain(build_lines(profile, huge, TODAY)[-1])

    assert last.endswith(": 123,456,788,999 (123,456,789,000++, 1--)")
    assert len(last) > profile.width
