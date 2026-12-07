from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")

import numpy as np
from PIL import Image

from card.portrait import (
    PortraitError,
    encode_png,
    extract_portrait,
    main,
    read_luminance,
)
from card.svg import png_size

if TYPE_CHECKING:
    from pathlib import Path

    from numpy.typing import NDArray


def picture() -> NDArray[np.float32]:
    """A 100 x 80 picture: faint grain everywhere, one bright block of 'characters'."""
    rng = np.random.default_rng(seed=1)
    luminance = rng.uniform(0, 20, size=(100, 80)).astype(np.float32)
    luminance[0, 0] = 30.0  # the brightest speck of background grain
    luminance[40:51, 20:61] = 200.0
    return luminance


def test_crops_to_the_characters_with_a_margin() -> None:
    portrait = extract_portrait(picture())

    # Characters on rows 40-50 and columns 20-60, plus 4 pixels before and 4 after.
    assert portrait.mask.shape == (51 + 4 - 36, 61 + 4 - 16)
    assert portrait.grain == 30.0


def test_removes_the_grain_and_scales_the_characters() -> None:
    portrait = extract_portrait(picture())

    floor = 30.0 + 3
    expected = round((200.0 - floor) / (255 - floor) * 255)
    assert portrait.mask.dtype == np.uint8
    assert portrait.mask[4:15, 4:45].min() == portrait.mask[4:15, 4:45].max() == expected
    assert portrait.mask[:4].max() == 0


def test_a_picture_without_characters_is_refused() -> None:
    with pytest.raises(PortraitError, match="no characters found"):
        extract_portrait(np.full((50, 50), 10.0, dtype=np.float32))


def test_main_writes_a_png_mask(tmp_path: Path) -> None:
    source = tmp_path / "picture.png"
    Image.fromarray(picture().round().astype(np.uint8)).save(source)
    output = tmp_path / "portrait.png"

    assert main([str(source), "--output", str(output)]) == 0

    assert png_size(output.read_bytes()) == (49, 19)
    assert np.array_equal(read_luminance(output), extract_portrait(picture()).mask)
    assert encode_png(extract_portrait(picture()).mask) == output.read_bytes()


def test_main_reports_unreadable_pictures(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("not a picture", encoding="utf-8")

    assert main([str(source)]) == 1
    assert main([str(tmp_path / "missing.png")]) == 1
    assert "cannot read" in caplog.text
    assert "does not exist" in caplog.text
