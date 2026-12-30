"""Windows display preferences that Qt does not report to QML."""

from __future__ import annotations

import ctypes
import sys

_SPI_GETCLIENTAREAANIMATION = 0x1042


def reduces_motion() -> bool:
    """Return whether "Animation effects" is switched off in Windows accessibility settings."""
    if sys.platform != "win32":
        return False
    animations_enabled = ctypes.c_int(1)
    succeeded = ctypes.windll.user32.SystemParametersInfoW(
        _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(animations_enabled), 0
    )
    return bool(succeeded) and not animations_enabled.value
