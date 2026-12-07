"""Fixtures shared by the tests."""

from __future__ import annotations

import datetime as dt

import pytest

from card.config import FONT_FILE
from card.content import Profile, parse_profile
from card.stats import Stats
from card.tests.helpers import make_png


@pytest.fixture
def profile_data() -> dict[str, object]:
    """Settings as they would be read from ``profile.toml``."""
    return {
        "user": "tester@host",
        "github_login": "tester",
        "birthday": dt.date(2004, 11, 21),
        "timezone": "Europe/London",
        "include_private": False,
        "width": 64,
        "info": [
            ["Kernel", "Software Engineer, TypeScript"],
            ["Uptime", "{uptime}"],
            [],
            ["Equipment.Data", "PostgreSQL, Prisma, Redis, S3"],
        ],
        "contact": [["Email.Personal", "tester@example.com"], ["Website", "www.example.com"]],
    }


@pytest.fixture
def profile(profile_data: dict[str, object]) -> Profile:
    return parse_profile(profile_data)


@pytest.fixture
def stats() -> Stats:
    return Stats(
        repos=17,
        contributed=25,
        stars=10,
        followers=18,
        commits=652,
        lines_added=2_230_764,
        lines_removed=551_492,
    )


@pytest.fixture(scope="session")
def font() -> bytes:
    return FONT_FILE.read_bytes()


@pytest.fixture(scope="session")
def portrait() -> bytes:
    return make_png(100, 102)
