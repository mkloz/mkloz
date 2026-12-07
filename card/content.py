"""Load and check ``card/profile.toml``, the words on the card."""

from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from card.config import PROFILE_FILE
from card.errors import CardError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

MIN_WIDTH: Final = 40
"""Narrowest right-hand column that still fits the GitHub stats rows."""

DEFAULT_TIMEZONE: Final = "Europe/London"


class ProfileError(CardError):
    """``profile.toml`` is missing, is not valid TOML, or holds an invalid setting."""


@dataclass(frozen=True, slots=True)
class Row:
    """One ``. Key: ...... value`` line on the card."""

    key: str
    value: str


@dataclass(frozen=True, slots=True)
class Profile:
    """Everything written on the card, as set in ``profile.toml``."""

    user: str
    github_login: str
    birthday: dt.date
    timezone: ZoneInfo
    include_private: bool
    width: int
    """Characters per line on the right-hand side."""
    info: tuple[Row | None, ...]
    """The top section; ``None`` is a ``.`` spacer line."""
    contact: tuple[Row, ...]


def load_profile(path: Path = PROFILE_FILE) -> Profile:
    """Read and check a profile file.

    Raises:
        ProfileError: The file is missing, is not valid TOML, or a setting is invalid.
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ProfileError(f"{path} does not exist") from error
    except tomllib.TOMLDecodeError as error:
        raise ProfileError(f"{path.name} is not valid TOML: {error}") from error
    return parse_profile(data, source=path.name)


def parse_profile(data: Mapping[str, object], *, source: str = "profile.toml") -> Profile:
    """Check already-parsed profile settings and turn them into a :class:`Profile`.

    Raises:
        ProfileError: Naming the first invalid setting.
    """
    settings = _Settings(data, source)
    info = settings.rows("info", spacers=True)
    if not any(info):
        raise ProfileError(f"{source}: 'info' needs at least one row")
    return Profile(
        user=settings.text("user"),
        github_login=settings.text("github_login"),
        birthday=settings.date("birthday"),
        timezone=settings.timezone("timezone", default=DEFAULT_TIMEZONE),
        include_private=settings.flag("include_private", default=False),
        width=settings.whole_number("width", minimum=MIN_WIDTH),
        info=info,
        contact=tuple(row for row in settings.rows("contact", spacers=False) if row),
    )


class _Settings:
    """Typed access to raw TOML settings, failing with a message that names the setting."""

    def __init__(self, data: Mapping[str, object], source: str) -> None:
        self._data = data
        self._source = source

    def _error(self, key: str, problem: str) -> ProfileError:
        return ProfileError(f"{self._source}: '{key}' {problem}")

    def _required(self, key: str) -> object:
        try:
            return self._data[key]
        except KeyError:
            raise self._error(key, "is missing") from None

    def text(self, key: str) -> str:
        value = self._required(key)
        if not isinstance(value, str) or not value.strip():
            raise self._error(key, "must be a non-empty string")
        return value

    def flag(self, key: str, *, default: bool) -> bool:
        value = self._data.get(key, default)
        if not isinstance(value, bool):
            raise self._error(key, "must be true or false")
        return value

    def whole_number(self, key: str, *, minimum: int) -> int:
        value = self._required(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise self._error(key, f"must be a whole number of at least {minimum}")
        return value

    def date(self, key: str) -> dt.date:
        value = self._required(key)
        # A TOML date-time is a datetime, which is also a date: only a bare date will do.
        if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
            raise self._error(key, "must be a date such as 2004-11-21")
        return value

    def timezone(self, key: str, *, default: str) -> ZoneInfo:
        name = self._data.get(key, default)
        if not isinstance(name, str):
            raise self._error(key, "must be a time zone name such as 'Europe/London'")
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise self._error(key, f"is not a known time zone: {name!r}") from error

    def rows(self, key: str, *, spacers: bool) -> tuple[Row | None, ...]:
        value = self._required(key)
        if not isinstance(value, list):
            raise self._error(key, 'must be a list of ["Key", "Value"] rows')
        expected = '["Key", "Value"] or []' if spacers else '["Key", "Value"]'
        rows: list[Row | None] = []
        for index, item in enumerate(value):
            if spacers and item == []:
                rows.append(None)
                continue
            match item:
                case [str(row_key), str(row_value)] if row_key.strip() and row_value.strip():
                    rows.append(Row(row_key, row_value))
                case _:
                    raise self._error(f"{key}[{index}]", f"must be {expected}")
        return tuple(rows)
