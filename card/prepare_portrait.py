#!/usr/bin/env python3
"""Turn an ASCII-art picture (light characters on a dark, grainy background) into the
two images the card uses:

  card/portrait.png   the characters only, cropped, white on black
  card/grain.png      a strip of the picture's background grain, tiled across the dark card

Run it on your own computer when you change the picture, then commit both files:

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

    # Grain: a 480 x 120 patch from the background above the head (or the top band).
    height = int(min(120, max(y0 - 4, band)))
    width = int(min(480, lum.shape[1]))
    left = (lum.shape[1] - width) // 2
    tile = lum[:height, left:left + width].astype(np.uint8)
    Image.fromarray(tile, "L").save(CARD / "grain.png", optimize=True)

    print(f"portrait.png: {x1 - x0} x {y1 - y0} px, grain.png: {width} x {height} px "
          f"(grain ceiling {floor - 3:.0f})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
