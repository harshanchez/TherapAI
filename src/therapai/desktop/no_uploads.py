"""Stop MediaPipe from sending usage reports to Google.

MediaPipe has no setting for this. Its Windows library reports to play.googleapis.com through
WinINet, whose functions it finds in a table that Windows fills in when the library loads. The
entry that sends a request is pointed at a function that always answers "failed".
Only this library's table changes, only in memory, so the rest of the app is not affected.
"""

from __future__ import annotations

import ctypes
import struct
import sys
from pathlib import Path
from typing import Any

# Nothing leaves the PC before this call, and it fails in the same way when a PC is offline, so
# MediaPipe copes. It crashes the whole app if the calls that only prepare a request fail.
BLOCKED = ("HttpSendRequestA",)
_CANNOT_BLOCK = (
    "Face reading stays off, because its usage reports to Google could not be blocked. "
    "Everything else still works."
)
_RETURN_NOTHING = b"\x31\xc0\xc3"  # xor eax, eax; ret
_READ_WRITE, _RUN_ONLY = 0x04, 0x20
_RESERVE_AND_COMMIT = 0x3000

_dead_end = 0


def mediapipe_library() -> Path:
    import mediapipe  # type: ignore[reportMissingImports]

    return Path(str(mediapipe.__file__)).parent / "tasks" / "c" / "libmediapipe.dll"


def internet_functions(base: int) -> dict[str, int]:
    """Return where a loaded library keeps the address of each WinINet function it uses."""

    def number(kind: str, offset: int) -> int:
        size = struct.calcsize(kind)
        return int(struct.unpack(kind, ctypes.string_at(base + offset, size))[0])

    header = number("<I", 0x3C)
    if number("<H", header + 24) != 0x20B:  # Not a 64-bit library.
        return {}
    imports = number("<I", header + 24 + 112 + 8)
    found: dict[str, int] = {}
    while imports and (name := number("<I", imports + 12)):
        if ctypes.string_at(base + name).lower() == b"wininet.dll":
            names, addresses = number("<I", imports), number("<I", imports + 16)
            while names and (entry := number("<Q", names)):
                if not entry >> 63:
                    found[ctypes.string_at(base + entry + 2).decode()] = base + addresses
                names, addresses = names + 8, addresses + 8
        imports += 20
    return found


def _kernel() -> Any:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.VirtualAlloc.restype = ctypes.c_void_p
    kernel.VirtualAlloc.argtypes = (
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.c_uint32,
    )
    kernel.VirtualProtect.argtypes = (
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32),
    )
    return kernel


def _protect(kernel: Any, address: int, size: int, protection: int) -> int:
    before = ctypes.c_uint32()
    if not kernel.VirtualProtect(address, size, protection, ctypes.byref(before)):
        raise OSError(ctypes.get_last_error(), "Memory could not be changed.")
    return before.value


def _make_dead_end(kernel: Any) -> int:
    """Make the function that always fails. It outlives Python, whose exit triggers a report."""

    global _dead_end
    if not _dead_end:
        address = kernel.VirtualAlloc(None, 4096, _RESERVE_AND_COMMIT, _READ_WRITE)
        if not address:
            raise OSError(ctypes.get_last_error(), "Memory could not be reserved.")
        ctypes.memmove(address, _RETURN_NOTHING, len(_RETURN_NOTHING))
        _protect(kernel, address, 4096, _RUN_ONLY)
        _dead_end = int(address)
    return _dead_end


def block_uploads(library: Path | None = None) -> None:
    """Cut MediaPipe off from the internet, or raise so that face reading does not start."""

    if sys.platform != "win32":
        raise RuntimeError(_CANNOT_BLOCK)
    try:
        # Windows returns the same copy when MediaPipe loads it, already blocked.
        loaded = ctypes.WinDLL(str(library or mediapipe_library()))
        functions = internet_functions(loaded._handle)
        kernel = _kernel()
        dead_end = _make_dead_end(kernel)
        for name in BLOCKED:
            place = functions[name]
            before = _protect(kernel, place, 8, _READ_WRITE)
            ctypes.c_uint64.from_address(place).value = dead_end
            _protect(kernel, place, 8, before)
    except (OSError, KeyError, ValueError) as exc:
        raise RuntimeError(_CANNOT_BLOCK) from exc
