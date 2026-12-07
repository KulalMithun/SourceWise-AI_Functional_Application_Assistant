"""Unit tests for deterministic graph-signal enhancement complexity scoring."""

from app.impact.scorer import ComplexitySignals, compute_indicative_complexity


def test_low_medium_high_complexity_thresholds() -> None:
    low = compute_indicative_complexity(
        ComplexitySignals(
            files_touched=1,
            layers_crossed=["Service"],
            schema_changes=False,
            dependent_count=1,
            has_tests_for_area=True,
        )
    )
    assert low.label == "Low"
    assert low.score <= 34

    medium = compute_indicative_complexity(
        ComplexitySignals(
            files_touched=3,
            layers_crossed=["API", "Service", "Data"],
            schema_changes=True,
            dependent_count=2,
            has_tests_for_area=True,
        )
    )
    assert medium.label == "Medium"
    assert 35 <= medium.score <= 67

    high = compute_indicative_complexity(
        ComplexitySignals(
            files_touched=6,
            layers_crossed=["UI", "API", "Service", "Data", "Integration"],
            schema_changes=True,
            dependent_count=8,
            has_tests_for_area=False,
        )
    )
    assert high.label == "High"
    assert high.score >= 68
