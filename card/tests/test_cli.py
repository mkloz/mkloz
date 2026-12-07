from __future__ import annotations

import logging

import pytest

from card.cli import EXIT_FAILURE, EXIT_OK, _Formatter, parser, run
from card.errors import CardError


def record(level: int, message: str) -> logging.LogRecord:
    return logging.LogRecord("card", level, __file__, 1, message, None, None)


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (logging.INFO, "Wrote profile-card.svg"),
        (logging.WARNING, "warning: Wrote profile-card.svg"),
        (logging.ERROR, "error: Wrote profile-card.svg"),
    ],
)
def test_plain_log_lines(level: int, expected: str) -> None:
    assert _Formatter(actions=False).format(record(level, "Wrote profile-card.svg")) == expected


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (logging.INFO, "100% done"),
        (logging.WARNING, "::warning::100%25 done%0Anext line"),
        (logging.ERROR, "::error::100%25 done%0Anext line"),
    ],
)
def test_github_actions_annotations(level: int, expected: str) -> None:
    message = "100% done" if level == logging.INFO else "100% done\nnext line"

    assert _Formatter(actions=True).format(record(level, message)) == expected


def test_run_reports_expected_failures_in_one_line(caplog: pytest.LogCaptureFixture) -> None:
    def fail() -> None:
        raise CardError("profile.toml: 'user' is missing")

    assert run(fail) == EXIT_FAILURE
    assert caplog.records[-1].getMessage() == "profile.toml: 'user' is missing"
    assert caplog.records[-1].exc_info is None


def test_run_lets_bugs_through() -> None:
    def broken() -> None:
        raise KeyError("bug")

    with pytest.raises(KeyError):
        run(broken)


def test_run_succeeds() -> None:
    assert run(lambda: None) == EXIT_OK


def test_parser() -> None:
    arguments = parser("card.build", "Build it.")

    assert arguments.prog == "python -m card.build"
    assert arguments.parse_args(["-v"]).verbose is True
    assert arguments.parse_args([]).verbose is False
