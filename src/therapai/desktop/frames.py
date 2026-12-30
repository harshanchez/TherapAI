"""In-memory frame conversion at the Qt/local-vision boundary."""

from __future__ import annotations

from typing import Any


def qimage_to_bgr(image: Any) -> Any:
    """Return an owned OpenCV-style BGR array without encoding or filesystem I/O."""

    import cv2  # type: ignore[reportMissingImports]
    import numpy as np  # type: ignore[reportMissingImports]
    from PySide6.QtGui import QImage

    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    if converted.isNull():
        raise RuntimeError("The live camera frame could not be prepared for local analysis.")
    height = converted.height()
    width = converted.width()
    bytes_per_line = converted.bytesPerLine()
    if height <= 0 or width <= 0 or bytes_per_line < width * 4:
        raise RuntimeError("The live camera frame has invalid dimensions.")

    rgba_rows = np.frombuffer(converted.constBits(), dtype=np.uint8).reshape(
        height,
        bytes_per_line,
    )
    rgba = rgba_rows[:, : width * 4].reshape(height, width, 4)
    # cvtColor allocates its result, so it can safely outlive the temporary QImage.
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)


def preview_pixel_metrics(image: Any) -> dict[str, bool | float | int]:
    """Assess a tiny rendered preview in memory without retaining its pixels."""

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    if image is None or image.isNull():
        return {
            "pixels_visible": False,
            "width": 0,
            "height": 0,
            "luminance_range": 0,
            "distinct_color_buckets": 0,
            "opaque_fraction": 0.0,
        }
    sample = image.scaled(
        64,
        36,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    ).convertToFormat(QImage.Format.Format_RGBA8888)
    luminance: list[int] = []
    color_buckets: set[tuple[int, int, int]] = set()
    opaque_pixels = 0
    for y in range(sample.height()):
        for x in range(sample.width()):
            color = sample.pixelColor(x, y)
            luminance.append(round(0.2126 * color.red() + 0.7152 * color.green() + 0.0722 * color.blue()))
            color_buckets.add((color.red() // 16, color.green() // 16, color.blue() // 16))
            if color.alpha() >= 224:
                opaque_pixels += 1
    pixel_count = max(1, sample.width() * sample.height())
    luminance_range = max(luminance, default=0) - min(luminance, default=0)
    opaque_fraction = opaque_pixels / pixel_count
    distinct_buckets = len(color_buckets)
    return {
        "pixels_visible": (
            opaque_fraction >= 0.90 and luminance_range >= 8 and distinct_buckets >= 4
        ),
        "width": sample.width(),
        "height": sample.height(),
        "luminance_range": luminance_range,
        "distinct_color_buckets": distinct_buckets,
        "opaque_fraction": opaque_fraction,
    }
