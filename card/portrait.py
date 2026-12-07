"""Turn an ASCII-art picture into ``card/portrait.png``, the mask behind the card's portrait.

The picture should be light characters on a dark background. The result keeps
only the characters, cropped, as white on black: the card uses its brightness as
a mask, so the portrait can take any colour. Faint background grain is removed.

Run it on your own computer when you change the picture, then commit the file::

    pip install --group portrait
    python -m card.portrait path/to/picture.png

Unlike the rest of the package, this tool needs Pillow and NumPy. The daily
workflow does not use it.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Final

try:
    import numpy as np
    from PIL import Image
except ModuleNotFoundError as missing:  # pragma: no cover - depends on the environment
    message = f"card.portrait needs Pillow and NumPy: pip install --group portrait ({missing})"
    raise ModuleNotFoundError(message, name=missing.name) from missing

from card.cli import configure_logging, parser, run
from card.config import PORTRAIT_FILE
from card.errors import CardError
from card.files import display_path, write_bytes_atomic

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence

    from numpy.typing import NDArray

BACKGROUND_BAND: Final = 20
"""The top 1/20 of the picture is taken to be background only."""
MIN_BAND_ROWS: Final = 8
GRAIN_MARGIN: Final = 3
"""Brightness added to the brightest background speck to get the grain floor."""
GLYPH_CONTRAST: Final = 12
"""How much brighter than the grain floor a pixel must be to count as a character."""
CROP_BEFORE: Final = 4
CROP_AFTER: Final = 5
"""Pixels of margin kept around the characters (after: one more, as slices end early)."""
WHITE: Final = 255

logger = logging.getLogger(__name__)


class PortraitError(CardError):
    """The picture cannot be read, or has no characters on it."""


@dataclass(frozen=True, slots=True)
class Portrait:
    """A portrait mask and what was cut away to make it."""

    mask: NDArray[np.uint8]
    """Characters as white on black, cropped to the characters plus a small margin."""
    grain: float
    """Brightness of the faintest background speck that was removed."""


def extract_portrait(luminance: NDArray[np.floating]) -> Portrait:
    """Return the characters of a greyscale picture as a mask.

    Args:
        luminance: The picture's brightness, from 0 (black) to 255 (white).

    Raises:
        PortraitError: No pixel stands out from the background.
    """
    height, width = luminance.shape
    band = max(MIN_BAND_ROWS, height // BACKGROUND_BAND)
    # The strip along the top is pure background: its brightest speck is the grain
    # ceiling, and anything clearly brighter belongs to a character.
    floor = float(luminance[:band].max()) + GRAIN_MARGIN
    rows, columns = np.nonzero(luminance > floor + GLYPH_CONTRAST)
    if columns.size == 0:
        raise PortraitError(
            "no characters found: the picture should be light characters on a dark background"
        )
    top, bottom = max(int(rows.min()) - CROP_BEFORE, 0), min(int(rows.max()) + CROP_AFTER, height)
    left, right = (
        max(int(columns.min()) - CROP_BEFORE, 0),
        min(int(columns.max()) + CROP_AFTER, width),
    )
    glyphs = np.clip((luminance - floor) / (WHITE - floor), 0, 1)[top:bottom, left:right]
    mask = (glyphs * WHITE).round().astype(np.uint8)
    return Portrait(mask=mask, grain=floor - GRAIN_MARGIN)


def read_luminance(path: Path) -> NDArray[np.float32]:
    """Read a picture as greyscale brightness from 0 to 255.

    Raises:
        PortraitError: The file is missing or is not a picture Pillow can read.
    """
    try:
        with Image.open(path) as picture:
            return np.asarray(picture.convert("L"), dtype=np.float32)
    except FileNotFoundError as error:
        raise PortraitError(f"{path} does not exist") from error
    except OSError as error:  # includes UnidentifiedImageError: not a picture Pillow knows
        raise PortraitError(f"cannot read {path} as a picture: {error}") from error


def encode_png(mask: NDArray[np.uint8]) -> bytes:
    """Return ``mask`` as an optimised greyscale PNG."""
    buffer = io.BytesIO()
    Image.fromarray(mask).save(buffer, format="PNG", optimize=True)  # 2-D uint8 is mode "L"
    return buffer.getvalue()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool; return the exit status."""
    arguments = parser("card.portrait", "Make the card's portrait mask from an ASCII-art picture.")
    arguments.add_argument("picture", type=Path, help="light characters on a dark background")
    arguments.add_argument(
        "-o",
        "--output",
        type=Path,
        default=PORTRAIT_FILE,
        help="where to write the mask (default: card/portrait.png)",
    )
    args = arguments.parse_args(argv)
    configure_logging(verbose=args.verbose)
    return run(partial(_convert, args))


def _convert(args: argparse.Namespace) -> None:
    portrait = extract_portrait(read_luminance(args.picture))
    output: Path = args.output
    write_bytes_atomic(output, encode_png(portrait.mask))
    rows, columns = portrait.mask.shape
    logger.info(
        "Wrote %s: %d x %d px; removed background grain up to brightness %.0f.",
        display_path(output),
        columns,
        rows,
        portrait.grain,
    )


if __name__ == "__main__":
    raise SystemExit(main())
