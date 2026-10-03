from __future__ import annotations

from therapai.evaluation.media_benchmark import assess_color_samples, summarize_samples


def test_media_benchmark_summary_reports_tail_latency() -> None:
    summary = summarize_samples([1.0, 2.0, 3.0, 4.0, 20.0])

    assert summary == {
        "samples": 5,
        "mean_ms": 6.0,
        "p50_ms": 3.0,
        "p95_ms": 20.0,
        "p99_ms": 20.0,
        "max_ms": 20.0,
    }


def test_media_benchmark_summary_handles_no_samples() -> None:
    summary = summarize_samples([])

    assert summary["samples"] == 0
    assert summary["mean_ms"] is None
    assert summary["p95_ms"] is None


def test_render_probe_accepts_small_color_conversion_differences() -> None:
    result = assess_color_samples(
        [(220, 40, 60), (40, 210, 90)],
        [(214, 45, 55), (46, 204, 96)],
        tolerance=10,
    )

    assert result["pixels_visible"] is True
    assert result["maximum_channel_error"] == 6


def test_render_probe_rejects_blank_output() -> None:
    result = assess_color_samples(
        [(220, 40, 60), (40, 210, 90)],
        [(0, 0, 0), (0, 0, 0)],
    )

    assert result["pixels_visible"] is False
