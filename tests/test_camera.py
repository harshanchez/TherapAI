from __future__ import annotations

import sys
from base64 import b64decode

import pytest

from therapai.desktop.camera import (
    CameraChoice,
    _encoded_buffer_to_qimage,
    aspect_crop_source_rect,
    choose_camera,
)


def test_choose_camera_prefers_persisted_id_then_name() -> None:
    devices = [
        CameraChoice("integrated-id", "Integrated Camera"),
        CameraChoice("obs-id", "OBS Virtual Camera"),
    ]

    assert choose_camera(devices, "obs-id", "") == devices[1]
    assert choose_camera(devices, "missing", "integrated camera") == devices[0]
    assert choose_camera(devices) == devices[0]
    assert choose_camera([]) is None


def test_encoded_mjpeg_buffer_is_decoded_into_qt_image() -> None:
    # A compact, independently encoded 1×1 PNG exercises the BufferMediaFrame
    # decoding path without depending on an image encoder plugin in the test host.
    encoded = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVQIHWOor68HAAL+AX4oABuOAAAAAElFTkSuQmCC"
    )
    decoded = _encoded_buffer_to_qimage(encoded)

    assert not decoded.isNull()
    assert decoded.width() == 1
    assert decoded.height() == 1


def test_aspect_crop_centers_wide_camera_frame() -> None:
    crop = aspect_crop_source_rect(1280, 720, 365, 280)

    assert crop.height() == 720
    assert crop.width() == pytest.approx(938.57, abs=0.01)
    assert crop.x() == pytest.approx(170.71, abs=0.01)


@pytest.mark.skipif(sys.platform != "win32", reason="WinRT is Windows-only")
def test_software_bitmap_is_copied_into_qt_owned_image() -> None:
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapPixelFormat,
        SoftwareBitmap,
    )
    from winrt.windows.storage.streams import Buffer

    from therapai.desktop.camera import _software_bitmap_to_qimage

    pixels = bytes([10, 20, 30, 255]) * 4
    source = Buffer(len(pixels))
    source.length = len(pixels)
    memoryview(source)[:] = pixels
    bitmap = SoftwareBitmap.create_copy_with_alpha_from_buffer(
        source,
        BitmapPixelFormat.BGRA8,
        2,
        2,
        BitmapAlphaMode.IGNORE,
    )
    try:
        image = _software_bitmap_to_qimage(bitmap)
    finally:
        bitmap.close()

    assert not image.isNull()
    assert image.width() == 2
    assert image.height() == 2
    assert image.pixelColor(0, 0).getRgb() == (30, 20, 10, 255)


@pytest.mark.skipif(sys.platform != "win32", reason="WinRT is Windows-only")
def test_software_bitmap_ignores_uninitialized_alpha_bytes() -> None:
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapPixelFormat,
        SoftwareBitmap,
    )
    from winrt.windows.storage.streams import Buffer

    from therapai.desktop.camera import _software_bitmap_to_qimage

    pixels = bytes([10, 20, 30, 0])
    source = Buffer(len(pixels))
    source.length = len(pixels)
    memoryview(source)[:] = pixels
    bitmap = SoftwareBitmap.create_copy_with_alpha_from_buffer(
        source,
        BitmapPixelFormat.BGRA8,
        1,
        1,
        BitmapAlphaMode.IGNORE,
    )
    try:
        image = _software_bitmap_to_qimage(bitmap)
    finally:
        bitmap.close()

    assert image.pixelColor(0, 0).getRgb() == (30, 20, 10, 255)
