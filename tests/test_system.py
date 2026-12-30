from __future__ import annotations

import ctypes
import sys

import pytest

from therapai.desktop import system


@pytest.mark.skipif(sys.platform != "win32", reason="Windows setting")
@pytest.mark.parametrize(("animations_on", "expected"), [(1, False), (0, True)])
def test_reduces_motion_follows_the_windows_animation_setting(
    monkeypatch: pytest.MonkeyPatch, animations_on: int, expected: bool
) -> None:
    def answer(_action: int, _size: int, value: object, _flags: int) -> int:
        value._obj.value = animations_on  # type: ignore[attr-defined]
        return 1

    monkeypatch.setattr(ctypes.windll.user32, "SystemParametersInfoW", answer)

    assert system.reduces_motion() is expected
