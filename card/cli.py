"""Plumbing shared by the command-line tools: arguments, logging and exit codes."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from typing import TYPE_CHECKING, Final

from card.errors import CardError

if TYPE_CHECKING:
    from collections.abc import Callable

EXIT_OK: Final = 0
EXIT_FAILURE: Final = 1

logger = logging.getLogger(__name__)


def parser(module: str, description: str) -> argparse.ArgumentParser:
    """Return an argument parser for ``python -m <module>`` with a ``--verbose`` flag."""
    result = argparse.ArgumentParser(prog=f"python -m {module}", description=description)
    result.add_argument("-v", "--verbose", action="store_true", help="log debugging details too")
    return result


def configure_logging(*, verbose: bool = False) -> None:
    """Log to stderr; inside GitHub Actions, warnings and errors become annotations."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_Formatter(actions=os.environ.get("GITHUB_ACTIONS") == "true"))
    # Without force=True this leaves logging alone when the host (such as pytest) set it up.
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=[handler])


def run(task: Callable[[], object]) -> int:
    """Run ``task`` and return the process exit status.

    A :class:`CardError` is logged as one line, without a traceback, and gives
    status 1. Any other exception propagates, since it points at a bug.
    """
    try:
        task()
    except CardError as error:
        logger.error("%s", error)  # noqa: TRY400 - expected failures need no traceback
        return EXIT_FAILURE
    return EXIT_OK


class _Formatter(logging.Formatter):
    """Plain messages, with warnings and errors marked so they stand out.

    Inside GitHub Actions they are written as workflow commands, which GitHub
    shows as annotations on the run's summary page.
    """

    def __init__(self, *, actions: bool) -> None:
        super().__init__("%(message)s")
        self._actions = actions

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        if record.levelno < logging.WARNING:
            return message
        level = "error" if record.levelno >= logging.ERROR else "warning"
        if self._actions:
            return f"::{level}::{_escape_command(message)}"
        return f"{level}: {message}"


def _escape_command(message: str) -> str:
    """Escape ``message`` as the data of a GitHub Actions workflow command."""
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
