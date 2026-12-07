"""Rebuild ``profile-card.svg`` and the README footer's "Last update" stamps.

Usage, from the repository root::

    python -m card.build [--now 2026-12-07T00:23:00Z] [--out-dir DIR] [-v]

Reads ``card/profile.toml`` for the words, ``card/portrait.png`` for the portrait
and ``card/cache/stats.json`` for the GitHub numbers (written by ``card.stats``).
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from card.cli import configure_logging, parser, run
from card.config import (
    CARD_FILE,
    FONT_FILE,
    PORTRAIT_FILE,
    STATS_FILE,
    THEMES,
    Theme,
    stamp_file,
)
from card.content import Profile, load_profile
from card.errors import CardError
from card.files import display_path, write_text_atomic
from card.stats import Stats, load_stats
from card.svg import png_size, render_card, render_stamp
from card.text import build_lines, line_length

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Outputs:
    """The built images, as SVG text."""

    card: str
    stamps: Mapping[Theme, str]


def build(
    profile: Profile, stats: Stats | None, *, now: dt.datetime, portrait: bytes, font: bytes
) -> Outputs:
    """Build the card and the update stamps as they stand at ``now``.

    The card's Uptime counts to ``now``'s date in the profile's time zone.
    """
    today = now.astimezone(profile.timezone).date()
    lines = build_lines(profile, stats, today)
    for number, line in enumerate(lines, start=1):
        excess = line_length(line) - profile.width
        if excess > 0:
            logger.warning(
                "Line %d of the card is %d character(s) wider than %d, "
                "so it is squeezed to fit: %r",
                number,
                excess,
                profile.width,
                "".join(span.text for span in line),
            )
    card = render_card(
        lines,
        columns=profile.width,
        title=f"{profile.user}: GitHub profile card",
        portrait=portrait,
        font=font,
    )
    return Outputs(card=card, stamps={theme: render_stamp(now, theme) for theme in THEMES})


def read_portrait(path: Path = PORTRAIT_FILE) -> bytes:
    """Read the portrait mask, checking that it is a PNG image.

    Raises:
        CardError: The file is missing or is not a PNG image.
    """
    try:
        data = path.read_bytes()
        png_size(data)
    except FileNotFoundError as error:
        raise CardError(f"{path} does not exist; make it with python -m card.portrait") from error
    except ValueError as error:
        raise CardError(f"{path.name}: {error}") from error
    return data


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool; return the exit status."""
    arguments = parser("card.build", "Rebuild the profile card and its update stamps.")
    arguments.add_argument(
        "--now",
        type=_aware_datetime,
        default=None,
        metavar="TIME",
        help="build as if at this ISO 8601 time with a time zone (default: now)",
    )
    arguments.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="write all the images into DIR instead of where the README expects them",
    )
    args = arguments.parse_args(argv)
    configure_logging(verbose=args.verbose)
    return run(partial(_build_and_write, args))


def _build_and_write(args: argparse.Namespace) -> None:
    profile = load_profile()
    stats = load_stats()
    if stats is None:
        logger.warning("%s not found: the GitHub numbers show as dashes.", STATS_FILE.name)
    now: dt.datetime = args.now or dt.datetime.now(dt.UTC)
    outputs = build(profile, stats, now=now, portrait=read_portrait(), font=FONT_FILE.read_bytes())
    out_dir: Path | None = args.out_dir
    targets = {CARD_FILE if out_dir is None else out_dir / CARD_FILE.name: outputs.card}
    for theme, stamp in outputs.stamps.items():
        target = stamp_file(theme)
        targets[target if out_dir is None else out_dir / target.name] = stamp
    for path, text in targets.items():
        changed = write_text_atomic(path, text)
        logger.info("%s %s", "Wrote" if changed else "Unchanged:", display_path(path))


def _aware_datetime(text: str) -> dt.datetime:
    """Parse ``--now``: an ISO 8601 time that says which time zone it is in."""
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not an ISO 8601 time: {text!r}") from error
    if moment.tzinfo is None:
        raise argparse.ArgumentTypeError(f"add a time zone, such as {text}Z for UTC")
    return moment


if __name__ == "__main__":
    raise SystemExit(main())
