"""Lay out the card's right-hand text as lines of styled spans.

Every line is ``profile.width`` characters wide, padded with dot leaders in the
style of the card this one is modelled on::

    mykhailo@kloz -——————————————————————————————————————————————-—-
    . Kernel: ........................ Software Engineer, TypeScript
    . Uptime: .......................... 22 years, 0 months, 16 days
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Iterable, Sequence

    from card.content import Profile
    from card.stats import Stats

EM_DASH: Final = "\N{EM DASH}"
MISSING: Final = EM_DASH
"""Shown in place of a number before the stats have been fetched."""
UPTIME: Final = "{uptime}"
"""Placeholder in ``profile.toml`` values, replaced with the age worked out today."""
BIRTHDAY_CAKE: Final = "\N{BIRTHDAY CAKE}"

BULLET: Final = ". "
SPACER: Final = "."
COLUMN_SEPARATOR: Final = " | "
LEFT_COLUMN_PERCENT: Final = 61
"""Share of a two-column stats row, after the separator, given to the left column."""
_SHORT_LEADER: Final = 2
"""Leaders up to this long are plain spaces: there is no room for dots."""


class Style(StrEnum):
    """How a span is coloured; the value is its CSS class name."""

    KEY = "key"
    VALUE = "value"
    DIM = "dim"
    ADDED = "added"
    REMOVED = "removed"


class Span(NamedTuple):
    """A run of text in one style; ``None`` uses the plain text colour."""

    text: str
    style: Style | None = None


Line = tuple[Span, ...]
"""One line of text; an empty line is a blank row."""


class Age(NamedTuple):
    """Time since a date, in whole years, months and days."""

    years: int
    months: int
    days: int


def line_length(line: Iterable[Span]) -> int:
    """Return how many characters ``line`` holds."""
    return sum(len(span.text) for span in line)


def leader(width: int) -> str:
    """Return a dot leader ``width`` characters long, such as ``" ..... "``.

    Leaders of one or two characters are spaces; zero or fewer give ``""``.
    """
    if width <= 0:
        return ""
    if width <= _SHORT_LEADER:
        return " " * width
    return f" {'.' * (width - 2)} "


def field(key: str, value: Sequence[Span], width: int, *, bullet: bool = True) -> Line:
    """Return ``. Key: ...... value``, padded with a dot leader to ``width`` characters.

    When the key and value leave no room, the leader shrinks to one space and the
    line comes out longer than ``width``.
    """
    head = (Span(BULLET, Style.DIM),) if bullet else ()
    used = line_length(head) + len(key) + len(":") + line_length(value)
    return (
        *head,
        Span(key, Style.KEY),
        Span(":"),
        Span(leader(max(width - used, 1)), Style.DIM),
        *value,
    )


def rule(title: str, width: int) -> Line:
    """Return a heading line, ``title -————…-—-``, ``width`` characters long."""
    dashes = max(width - len(title) - len(" -") - len("-—-"), 0)
    return (Span(title), Span(f" -{EM_DASH * dashes}-{EM_DASH}-", Style.DIM))


def age(birthday: dt.date, today: dt.date) -> Age:
    """Return the time from ``birthday`` to ``today``.

    A month is counted on the same day of the month, or on the month's last day
    when it is shorter: from 31 January, one month is up on 28 or 29 February.

    Raises:
        ValueError: ``today`` is before ``birthday``.
    """
    if today < birthday:
        raise ValueError(f"{today} is before the birthday {birthday}")
    months = (today.year - birthday.year) * 12 + today.month - birthday.month
    if _add_months(birthday, months) > today:
        months -= 1
    days = (today - _add_months(birthday, months)).days
    years, months = divmod(months, 12)
    return Age(years, months, days)


def uptime(birthday: dt.date, today: dt.date) -> str:
    """Return the card's Uptime, such as ``22 years, 0 months, 16 days``.

    A birthday cake is added on the birthday itself.
    """
    time_alive = age(birthday, today)
    text = ", ".join(
        _count(number, unit)
        for number, unit in zip(time_alive, ("year", "month", "day"), strict=True)
    )
    if time_alive.months == time_alive.days == 0:
        text += f" {BIRTHDAY_CAKE}"
    return text


def build_lines(profile: Profile, stats: Stats | None, today: dt.date) -> list[Line]:
    """Return every line of the card's right-hand side, top to bottom.

    ``stats`` is ``None`` until the GitHub numbers have been fetched; they show
    as dashes until then.
    """
    width = profile.width
    age_text = uptime(profile.birthday, today)
    lines: list[Line] = [rule(profile.user, width)]
    for row in profile.info:
        if row is None:
            lines.append((Span(SPACER, Style.DIM),))
        else:
            value = row.value.replace(UPTIME, age_text)
            lines.append(field(row.key, (Span(value, Style.VALUE),), width))
    lines += [(), rule("- Contact", width)]
    lines += (field(row.key, (Span(row.value, Style.VALUE),), width) for row in profile.contact)
    lines += [(), rule("- GitHub Stats", width), *_stats_lines(stats, width)]
    return lines


@dataclass(frozen=True, slots=True)
class _Figures:
    """The GitHub numbers as written on the card."""

    repos: str = MISSING
    contributed: str = MISSING
    stars: str = MISSING
    followers: str = MISSING
    commits: str = MISSING
    lines_net: str = MISSING
    lines_added: str = MISSING
    lines_removed: str = MISSING

    @classmethod
    def of(cls, stats: Stats | None) -> _Figures:
        if stats is None:
            return cls()
        return cls(
            repos=f"{stats.repos:,}",
            contributed=f"{stats.contributed:,}",
            stars=f"{stats.stars:,}",
            followers=f"{stats.followers:,}",
            commits=f"{stats.commits:,}",
            lines_net=f"{stats.lines_net:,}",
            lines_added=f"{stats.lines_added:,}",
            lines_removed=f"{stats.lines_removed:,}",
        )


def _stats_lines(stats: Stats | None, width: int) -> list[Line]:
    """Return the rows under "GitHub Stats": two rows of two columns, then lines of code."""
    figures = _Figures.of(stats)
    left = (width - len(COLUMN_SEPARATOR)) * LEFT_COLUMN_PERCENT // 100
    right = width - left - len(COLUMN_SEPARATOR)
    separator = Span(COLUMN_SEPARATOR)

    def value(text: str) -> Line:
        return (Span(text, Style.VALUE),)

    repos = (
        Span(figures.repos, Style.VALUE),
        Span(" {"),
        Span("Contributed", Style.KEY),
        Span(": "),
        Span(figures.contributed, Style.VALUE),
        Span("}"),
    )
    lines_of_code = _lines_of_code(figures, width, compact=False)
    if line_length(lines_of_code) > width:
        # Big numbers lose the spaces inside the brackets before the row has to be squeezed.
        lines_of_code = _lines_of_code(figures, width, compact=True)
    return [
        (
            *field("Repos", repos, left),
            separator,
            *field("Stars", value(figures.stars), right, bullet=False),
        ),
        (
            *field("Commits", value(figures.commits), left),
            separator,
            *field("Followers", value(figures.followers), right, bullet=False),
        ),
        lines_of_code,
    ]


def _lines_of_code(figures: _Figures, width: int, *, compact: bool) -> Line:
    """Return ``. Lines of Code on GitHub: ... net ( added++, removed-- )``."""
    opening, closing = (" (", ")") if compact else (" ( ", " )")
    value = (
        Span(figures.lines_net, Style.VALUE),
        Span(opening),
        Span(f"{figures.lines_added}++", Style.ADDED),
        Span(", "),
        Span(f"{figures.lines_removed}--", Style.REMOVED),
        Span(closing),
    )
    return field("Lines of Code on GitHub", value, width)


def _add_months(day: dt.date, months: int) -> dt.date:
    """Return ``day`` moved on by ``months``, keeping to the end of shorter months."""
    year, month_index = divmod(day.month - 1 + months, 12)
    year += day.year
    month = month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return day.replace(year=year, month=month, day=min(day.day, last_day))


def _count(number: int, unit: str) -> str:
    return f"{number} {unit}" if number == 1 else f"{number} {unit}s"
