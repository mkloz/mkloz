from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from card.config import CARD_FILE
from card.files import display_path, write_bytes_atomic, write_text_atomic

if TYPE_CHECKING:
    from pathlib import Path


def test_writes_new_files_and_their_folders(tmp_path: Path) -> None:
    path = tmp_path / "new" / "folder" / "file.svg"

    assert write_text_atomic(path, "<svg/>\n") is True

    assert path.read_text(encoding="utf-8") == "<svg/>\n"
    assert path.stat().st_mode & 0o777 == 0o644


def test_leaves_unchanged_files_alone(tmp_path: Path) -> None:
    path = tmp_path / "file.svg"
    write_text_atomic(path, "same")
    os.utime(path, (1_000_000_000, 1_000_000_000))

    assert write_text_atomic(path, "same") is False
    assert path.stat().st_mtime == 1_000_000_000

    assert write_text_atomic(path, "different") is True
    assert path.read_text(encoding="utf-8") == "different"


def test_a_failed_write_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "file.bin"
    write_bytes_atomic(path, b"old")

    def broken_replace(*_: object) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr("pathlib.Path.replace", broken_replace)
    with pytest.raises(OSError, match="disk full"):
        write_bytes_atomic(path, b"new")

    assert path.read_bytes() == b"old"
    assert [entry.name for entry in tmp_path.iterdir()] == ["file.bin"]


def test_display_path(tmp_path: Path) -> None:
    assert display_path(CARD_FILE) == "profile-card.svg"
    assert display_path(tmp_path / "x.svg") == str(tmp_path / "x.svg")
