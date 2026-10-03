from __future__ import annotations

import pytest

from therapai.desktop.calibration import PersonalExpressionCalibrator


def test_calibration_is_disabled_by_default() -> None:
    calibrator = PersonalExpressionCalibrator()
    calibrator.configure(
        enabled=False,
        examples=[("happiness", "neutral")] * 5,
    )

    result = calibrator.apply({"happiness": 0.60, "neutral": 0.40})

    assert result.applied is False
    assert result.scores == pytest.approx({"happiness": 0.60, "neutral": 0.40})


def test_calibration_requires_three_corrections_for_the_same_raw_class() -> None:
    calibrator = PersonalExpressionCalibrator()
    calibrator.configure(
        enabled=True,
        examples=[("happiness", "neutral"), ("happiness", "neutral")],
    )

    result = calibrator.apply({"happiness": 0.60, "neutral": 0.40})

    assert result.applied is False
    assert result.examples == 2


def test_calibration_blends_bounded_user_distribution_without_retraining() -> None:
    calibrator = PersonalExpressionCalibrator()
    calibrator.configure(
        enabled=True,
        examples=[("happy", "neutral")] * 3,
    )

    result = calibrator.apply({"happiness": 0.60, "neutral": 0.40})

    assert result.applied is True
    assert result.source_label == "happiness"
    assert result.examples == 3
    assert result.strength == pytest.approx(0.25)
    assert result.scores["neutral"] == pytest.approx(0.55)
    assert result.scores["happiness"] == pytest.approx(0.45)
    assert sum(result.scores.values()) == pytest.approx(1.0)


def test_corrections_only_affect_the_matching_raw_class() -> None:
    calibrator = PersonalExpressionCalibrator()
    calibrator.configure(
        enabled=True,
        examples=[("happiness", "neutral")] * 6,
    )

    result = calibrator.apply({"sadness": 0.70, "neutral": 0.30})

    assert result.applied is False
    assert result.examples == 0
