from __future__ import annotations

import ctypes
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("mediapipe")
if sys.platform != "win32":
    pytest.skip("Blocks a Windows library.", allow_module_level=True)

from therapai.desktop import emotion, no_uploads


@pytest.fixture
def library(tmp_path: Path) -> Path:
    """A separate copy, so that no test depends on what another one already blocked."""

    return Path(shutil.copy(no_uploads.mediapipe_library(), tmp_path / "copy_of_mediapipe.dll"))


def test_mediapipe_cannot_open_a_connection(library: Path) -> None:
    before = no_uploads.internet_functions(ctypes.WinDLL(str(library))._handle)
    assert set(no_uploads.BLOCKED) <= set(before)

    no_uploads.block_uploads(library)

    after = no_uploads.internet_functions(ctypes.WinDLL(str(library))._handle)
    for name in no_uploads.BLOCKED:
        address = ctypes.c_void_p.from_address(after[name]).value
        assert address is not None
        dead_end = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)(address)
        assert dead_end(b"anything") is None, name


def test_only_that_library_is_blocked(library: Path, tmp_path: Path) -> None:
    other = Path(shutil.copy(library, tmp_path / "another_program.dll"))
    place = no_uploads.internet_functions(ctypes.WinDLL(str(other))._handle)["HttpSendRequestA"]
    before = ctypes.c_uint64.from_address(place).value

    no_uploads.block_uploads(library)

    assert ctypes.c_uint64.from_address(place).value == before


def test_blocking_twice_is_harmless(library: Path) -> None:
    no_uploads.block_uploads(library)
    no_uploads.block_uploads(library)


def test_a_library_that_sends_some_other_way_is_refused() -> None:
    with pytest.raises(RuntimeError, match="Face reading stays off"):
        no_uploads.block_uploads(Path("kernel32.dll"))


def test_face_reading_does_not_start_when_uploads_cannot_be_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail() -> None:
        raise RuntimeError("Face reading stays off.")

    monkeypatch.setattr(emotion, "block_uploads", fail)
    monkeypatch.setattr(
        emotion.EmotionAnalyzer,
        "_ensure_task_asset",
        lambda *_args: pytest.fail("face reading went on"),
    )
    with pytest.raises(RuntimeError, match="Face reading stays off"):
        emotion.EmotionAnalyzer().prepare()
