from __future__ import annotations

from PySide6.QtGui import QColor, QImage, QPainter

from therapai.desktop.frames import preview_pixel_metrics


def patterned_image() -> QImage:
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.fillRect(0, 0, 32, 18, QColor(220, 40, 60))
    painter.fillRect(32, 0, 32, 18, QColor(40, 210, 90))
    painter.fillRect(0, 18, 32, 18, QColor(50, 100, 230))
    painter.fillRect(32, 18, 32, 18, QColor(235, 180, 40))
    painter.end()
    return image


def test_preview_pixel_metrics_accept_varied_opaque_pixels() -> None:
    metrics = preview_pixel_metrics(patterned_image())

    assert metrics["pixels_visible"] is True
    assert metrics["luminance_range"] >= 8
    assert metrics["distinct_color_buckets"] == 4


def test_preview_pixel_metrics_reject_uniform_background() -> None:
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(16, 29, 42))

    metrics = preview_pixel_metrics(image)

    assert metrics["pixels_visible"] is False
    assert metrics["luminance_range"] == 0
    assert metrics["distinct_color_buckets"] == 1
