from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import pytest

from card.config import PROFILE_FILE
from card.content import ProfileError, Row, load_profile, parse_profile

if TYPE_CHECKING:
    from pathlib import Path


def test_the_real_profile_loads() -> None:
    profile = load_profile(PROFILE_FILE)

    assert profile.github_login == "mkloz"
    assert profile.width == 64
    assert profile.birthday == dt.date(2004, 11, 21)
    assert any(row and row.value == "{uptime}" for row in profile.info)


def test_parses_rows_spacers_and_settings(profile_data: dict[str, object]) -> None:
    profile = parse_profile(profile_data)

    assert profile.user == "tester@host"
    assert profile.timezone.key == "Europe/London"
    assert profile.include_private is False
    assert profile.info == (
        Row("Kernel", "Software Engineer, TypeScript"),
        Row("Uptime", "{uptime}"),
        None,
        Row("Equipment.Data", "PostgreSQL, Prisma, Redis, S3"),
    )
    assert profile.contact[0] == Row("Email.Personal", "tester@example.com")


def test_optional_settings_have_defaults(profile_data: dict[str, object]) -> None:
    del profile_data["timezone"], profile_data["include_private"]

    profile = parse_profile(profile_data)

    assert profile.timezone.key == "Europe/London"
    assert profile.include_private is False


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("user", None, "'user' is missing"),
        ("user", "  ", "'user' must be a non-empty string"),
        ("github_login", 42, "'github_login' must be a non-empty string"),
        ("birthday", "2004-11-21", "'birthday' must be a date"),
        ("birthday", dt.datetime(2004, 11, 21, tzinfo=dt.UTC), "'birthday' must be a date"),
        ("timezone", "Mars/Olympus_Mons", "'timezone' is not a known time zone"),
        ("timezone", 0, "'timezone' must be a time zone name"),
        ("include_private", "yes", "'include_private' must be true or false"),
        ("width", 39, "'width' must be a whole number of at least 40"),
        ("width", True, "'width' must be a whole number"),
        ("width", 64.0, "'width' must be a whole number"),
        ("info", "Kernel", "'info' must be a list"),
        ("info", [["Kernel"]], "'info[0]' must be"),
        ("info", [["Kernel", "Linux", "extra"]], "'info[0]' must be"),
        ("info", [["Kernel", ""]], "'info[0]' must be"),
        ("info", [[]], "'info' needs at least one row"),
        ("contact", [[]], '\'contact[0]\' must be ["Key", "Value"]'),
        ("contact", [["Email", 7]], "'contact[0]' must be"),
    ],
)
def test_rejects_invalid_settings(
    profile_data: dict[str, object], key: str, value: object, message: str
) -> None:
    if value is None:
        del profile_data[key]
    else:
        profile_data[key] = value

    with pytest.raises(ProfileError, match=message.replace("[", r"\[")):
        parse_profile(profile_data, source="test.toml")


def test_errors_name_the_file(profile_data: dict[str, object]) -> None:
    del profile_data["user"]

    with pytest.raises(ProfileError, match=r"^test\.toml: 'user' is missing$"):
        parse_profile(profile_data, source="test.toml")


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="does not exist"):
        load_profile(tmp_path / "profile.toml")


def test_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "profile.toml"
    path.write_text('user = "unterminated\n', encoding="utf-8")

    with pytest.raises(ProfileError, match=r"profile\.toml is not valid TOML"):
        load_profile(path)
