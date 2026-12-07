#!/usr/bin/env python3
"""Turn an ASCII-art picture (light characters on a dark background) into
card/portrait.png: the characters only, cropped, white on black, with any
background grain removed.

Run it on your own computer when you change the picture, then commit the file:

  pip install pillow numpy
  python card/prepare_portrait.py path/to/picture.png

The daily workflow does not need this script.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

CARD = Path(__file__).resolve().parent


def main(path: str) -> None:
    lum = np.asarray(Image.open(path).convert("L")).astype(np.float32)

    # The strip along the top edge is pure background: its brightest speck is the
    # grain ceiling. Anything brighter belongs to a character.
    band = max(8, lum.shape[0] // 20)
    floor = float(lum[:band].max()) + 3
    ys, xs = np.where(lum > floor + 12)
    if len(xs) == 0:
        sys.exit("No characters found: is the picture light characters on a dark background?")
    x0, x1 = max(xs.min() - 4, 0), min(xs.max() + 5, lum.shape[1])
    y0, y1 = max(ys.min() - 4, 0), min(ys.max() + 5, lum.shape[0])

    glyphs = np.clip((lum - floor) / (255 - floor), 0, 1)[y0:y1, x0:x1]
    Image.fromarray((glyphs * 255).round().astype(np.uint8), "L").save(
        CARD / "portrait.png", optimize=True)
    print(f"portrait.png: {x1 - x0} x {y1 - y0} px (background grain below {floor - 3:.0f} removed)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
