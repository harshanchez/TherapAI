"""Non-interactive benchmark for the desktop's native frame-delivery boundary."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
from collections.abc import Sequence
from math import ceil
from pathlib import Path
from statistics import fmean
from time import perf_counter, process_time, sleep
from typing import Any

from therapai.desktop.frames import qimage_to_bgr


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def summarize_samples(values: Sequence[float]) -> dict[str, float | int | None]:
    """Summarize millisecond samples without hiding slow-tail behavior."""

    return {
        "samples": len(values),
        "mean_ms": fmean(values) if values else None,
        "p50_ms": _percentile(values, 0.50),
        "p95_ms": _percentile(values, 0.95),
        "p99_ms": _percentile(values, 0.99),
        "max_ms": max(values) if values else None,
    }


def assess_color_samples(
    expected: Sequence[tuple[int, int, int]],
    actual: Sequence[tuple[int, int, int]],
    *,
    tolerance: int = 35,
) -> dict[str, Any]:
    """Decide whether a scene-graph capture contains the injected color pattern."""

    if len(expected) != len(actual) or not expected:
        return {
            "pixels_visible": False,
            "sample_count": len(actual),
            "maximum_channel_error": None,
            "mean_channel_error": None,
        }
    errors = [
        abs(expected_channel - actual_channel)
        for expected_pixel, actual_pixel in zip(expected, actual, strict=True)
        for expected_channel, actual_channel in zip(expected_pixel, actual_pixel, strict=True)
    ]
    maximum_error = max(errors)
    return {
        "pixels_visible": maximum_error <= tolerance,
        "sample_count": len(actual),
        "maximum_channel_error": maximum_error,
        "mean_channel_error": fmean(errors),
    }


def _working_set_bytes() -> int | None:
    """Return this process's Windows working set without adding a runtime dependency."""

    if sys.platform != "win32":
        return None

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("page_fault_count", ctypes.c_ulong),
            ("peak_working_set_size", ctypes.c_size_t),
            ("working_set_size", ctypes.c_size_t),
            ("quota_peak_paged_pool_usage", ctypes.c_size_t),
            ("quota_paged_pool_usage", ctypes.c_size_t),
            ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
            ("quota_non_paged_pool_usage", ctypes.c_size_t),
            ("pagefile_usage", ctypes.c_size_t),
            ("peak_pagefile_usage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    try:
        libraries = ctypes.windll  # type: ignore[attr-defined]
        get_current_process = libraries.kernel32.GetCurrentProcess
        get_current_process.argtypes = []
        get_current_process.restype = ctypes.c_void_p
        get_process_memory_info = libraries.psapi.GetProcessMemoryInfo
        get_process_memory_info.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ProcessMemoryCounters),
            ctypes.c_ulong,
        ]
        get_process_memory_info.restype = ctypes.c_int
        process = get_current_process()
        succeeded = get_process_memory_info(
            process,
            ctypes.byref(counters),
            counters.cb,
        )
    except (AttributeError, OSError):
        return None
    return int(counters.working_set_size) if succeeded else None


def run_media_benchmark(
    *,
    duration_seconds: float = 3.0,
    width: int = 1280,
    height: int = 720,
    target_fps: float = 30.0,
) -> dict[str, Any]:
    """Exercise QML VideoOutput delivery and the in-memory analysis conversion."""

    if duration_seconds <= 0 or width <= 0 or height <= 0 or target_fps <= 0:
        raise ValueError("Duration, dimensions, and target FPS must all be positive.")

    # The harness has a real QML VideoOutput but no visible interactive window.
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
    from PySide6.QtMultimedia import QVideoFrame, QVideoSink
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow

    _application = QGuiApplication.instance() or QGuiApplication(
        ["therapai-media-benchmark"]
    )
    engine = QQmlApplicationEngine()
    engine.loadData(
        b"""
import QtQuick
import QtMultimedia
Window {
    width: 640
    height: 360
    visible: true
    color: "#07111b"
    VideoOutput {
        anchors.fill: parent
        fillMode: VideoOutput.PreserveAspectCrop
        Component.onCompleted: videoSink.objectName = "benchmarkVideoSink"
    }
}
"""
    )
    if not engine.rootObjects():
        raise RuntimeError("The offscreen QML benchmark scene could not be created.")
    root = engine.rootObjects()[0]
    if not isinstance(root, QQuickWindow):
        raise RuntimeError("The QML benchmark root is not a renderable window.")
    sink = root.findChild(QVideoSink, "benchmarkVideoSink")
    if sink is None:
        raise RuntimeError("The QML VideoOutput did not expose its native video sink.")

    observed_frames = 0

    def note_frame(_frame: QVideoFrame) -> None:
        nonlocal observed_frames
        observed_frames += 1

    sink.videoFrameChanged.connect(note_frame)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    publish_latencies: list[float] = []
    conversion_latencies: list[float] = []
    submitted_frames = 0
    memory_before = _working_set_bytes()
    cpu_started = process_time()
    wall_started = perf_counter()
    deadline = wall_started + duration_seconds
    next_frame_at = wall_started
    frame_interval = 1.0 / target_fps

    while perf_counter() < deadline:
        now = perf_counter()
        if now < next_frame_at:
            sleep(next_frame_at - now)
        image.fill(QColor((submitted_frames * 7) % 255, 72, 146))
        frame = QVideoFrame(image.copy())

        publish_started = perf_counter()
        sink.setVideoFrame(frame)
        QCoreApplication.processEvents()
        publish_latencies.append((perf_counter() - publish_started) * 1000.0)

        conversion_started = perf_counter()
        converted = qimage_to_bgr(image)
        conversion_latencies.append((perf_counter() - conversion_started) * 1000.0)
        if converted.shape != (height, width, 3):
            raise RuntimeError("The in-memory conversion returned unexpected dimensions.")

        submitted_frames += 1
        next_frame_at += frame_interval

    wall_seconds = perf_counter() - wall_started
    cpu_seconds = process_time() - cpu_started
    memory_after = _working_set_bytes()
    measured_submissions = submitted_frames
    measured_events = observed_frames

    probe_colors = [
        QColor(220, 40, 60),
        QColor(40, 210, 90),
        QColor(50, 100, 230),
        QColor(235, 180, 40),
    ]
    probe = QImage(640, 360, QImage.Format.Format_RGB32)
    painter = QPainter(probe)
    painter.fillRect(0, 0, 320, 180, probe_colors[0])
    painter.fillRect(320, 0, 320, 180, probe_colors[1])
    painter.fillRect(0, 180, 320, 180, probe_colors[2])
    painter.fillRect(320, 180, 320, 180, probe_colors[3])
    painter.end()
    sink.setVideoFrame(QVideoFrame(probe))
    for _ in range(5):
        QCoreApplication.processEvents()
        sleep(0.02)
    rendered = root.grabWindow()
    sample_points = [(160, 90), (480, 90), (160, 270), (480, 270)]
    actual_colors = (
        [rendered.pixelColor(x, y) for x, y in sample_points]
        if not rendered.isNull()
        else [QColor(0, 0, 0) for _ in sample_points]
    )
    render_probe = assess_color_samples(
        [(color.red(), color.green(), color.blue()) for color in probe_colors],
        [(color.red(), color.green(), color.blue()) for color in actual_colors],
    )
    render_probe.update(
        {
            "grab_succeeded": not rendered.isNull(),
            "captured_width": rendered.width(),
            "captured_height": rendered.height(),
            "expected_rgb": [
                [color.red(), color.green(), color.blue()] for color in probe_colors
            ],
            "actual_rgb": [
                [color.red(), color.green(), color.blue()] for color in actual_colors
            ],
            "background_only": all(
                max(
                    abs(color.red() - 7),
                    abs(color.green() - 17),
                    abs(color.blue() - 27),
                )
                <= 10
                for color in actual_colors
            ),
        }
    )
    logical_processors = max(1, os.cpu_count() or 1)
    single_core_cpu = 100.0 * cpu_seconds / wall_seconds if wall_seconds > 0 else None
    normalized_cpu = (
        single_core_cpu / logical_processors if single_core_cpu is not None else None
    )
    root.deleteLater()
    QCoreApplication.processEvents()

    return {
        "schema_version": 1,
        "mode": "synthetic_offscreen_qml_video_output",
        "settings": {
            "duration_seconds": duration_seconds,
            "width": width,
            "height": height,
            "target_fps": target_fps,
        },
        "native_sink": {
            "submitted_frames": measured_submissions,
            "observed_frame_events": measured_events,
            "event_difference": measured_submissions - measured_events,
            "achieved_fps": measured_submissions / wall_seconds if wall_seconds > 0 else None,
            "submission_latency": summarize_samples(publish_latencies),
        },
        "render_probe": render_probe,
        "frame_conversion": {
            "rgba_to_owned_bgr_latency": summarize_samples(conversion_latencies),
        },
        "process": {
            "wall_seconds": wall_seconds,
            "cpu_seconds": cpu_seconds,
            "logical_processors": logical_processors,
            "cpu_percent_single_core_equivalent": single_core_cpu,
            "normalized_cpu_capacity_percent": normalized_cpu,
            "working_set_before_bytes": memory_before,
            "working_set_after_bytes": memory_after,
            "working_set_delta_bytes": (
                memory_after - memory_before
                if memory_before is not None and memory_after is not None
                else None
            ),
        },
        "limitations": [
            "Synthetic frames do not exercise WinRT camera capture or driver sharing.",
            "The offscreen scene does not prove that raw pixels are visible during Teams or Meet.",
            "Expression-model inference is measured by therapai-emotion-eval, not this harness.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    report = run_media_benchmark(
        duration_seconds=arguments.duration,
        width=arguments.width,
        height=arguments.height,
        target_fps=arguments.fps,
    )
    encoded = json.dumps(report, indent=2)
    if arguments.output is not None:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
