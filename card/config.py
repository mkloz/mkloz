"""Paths, colours and sizes shared across the card package."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from collections.abc import Mapping

PACKAGE_DIR: Final = Path(__file__).resolve().parent
REPO_ROOT: Final = PACKAGE_DIR.parent

PROFILE_FILE: Final = PACKAGE_DIR / "profile.toml"
PORTRAIT_FILE: Final = PACKAGE_DIR / "portrait.png"
FONT_FILE: Final = PACKAGE_DIR / "font" / "CardMono.woff"
STATS_FILE: Final = PACKAGE_DIR / "cache" / "stats.json"
COUNTS_FILE: Final = PACKAGE_DIR / "cache" / "loc.json"
CARD_FILE: Final = REPO_ROOT / "profile-card.svg"
BUTTONS_DIR: Final = REPO_ROOT / "assets" / "contacts"

Theme = Literal["light", "dark"]
THEMES: Final[tuple[Theme, ...]] = ("light", "dark")

# The card and the buttons embed CardMono, a renamed subset of DejaVu Sans Mono.
FONT_FAMILY: Final = '"CardMono","DejaVu Sans Mono",Consolas,Menlo,monospace'
FONT_ADVANCE: Final = 1233 / 2048
"""Width of one CardMono character, in em."""

# The README footer's update stamp uses GitHub's own interface font and text colours.
STAMP_FONT_FAMILY: Final = (
    '-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif'
)
STAMP_COLOURS: Final[Mapping[Theme, str]] = MappingProxyType(
    {"light": "#1f2328", "dark": "#f0f6fc"}
)


@dataclass(frozen=True, slots=True)
class Palette:
    """Colours of the card, shared with the contact buttons under it."""

    background: str = "#000000"
    portrait: str = "#f2ede4"
    text: str = "#f2ede4"
    key: str = "#c9a043"
    value: str = "#f2ede4"
    dim: str = "#5f5b54"
    added: str = "#40a8c9"
    removed: str = "#c27091"


@dataclass(frozen=True, slots=True)
class Layout:
    """Sizes of the card's right-hand text, in SVG pixels."""

    font_size: int = 16
    line_height: int = 20
    padding: int = 16
    """Space left of the portrait and right of the text."""
    gap: int = 26
    """Space between the portrait and the text."""
    first_baseline: int = 30


PALETTE: Final = Palette()
LAYOUT: Final = Layout()


def stamp_file(theme: Theme) -> Path:
    """Return where the README footer's update stamp for ``theme`` is kept."""
    return PACKAGE_DIR / f"last-update-{theme}.svg"
