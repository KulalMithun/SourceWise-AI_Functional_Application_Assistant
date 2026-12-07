"""Deterministic graph-signal complexity formula for enhancement impact analysis."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ComplexitySignals:
    files_touched: int
    layers_crossed: list[str]
    schema_changes: bool
    dependent_count: int
    has_tests_for_area: bool


@dataclass(frozen=True)
class ComplexityResult:
    label: Literal["Low", "Medium", "High"]
    score: int
    signals: ComplexitySignals
    breakdown: dict[str, int]


def compute_indicative_complexity(signals: ComplexitySignals) -> ComplexityResult:
    """Compute Low/Medium/High complexity (0-100) deterministically from graph signals."""
    files_pts = min(30, signals.files_touched * 5)
    layers_pts = min(25, len(set(signals.layers_crossed)) * 6)
    schema_pts = 20 if signals.schema_changes else 0
    dependents_pts = min(15, signals.dependent_count * 3)
    # Missing test coverage increases verification risk/complexity
    test_risk_pts = 0 if signals.has_tests_for_area else 10

    total = min(100, files_pts + layers_pts + schema_pts + dependents_pts + test_risk_pts)
    if total <= 34:
        label: Literal["Low", "Medium", "High"] = "Low"
    elif total <= 67:
        label = "Medium"
    else:
        label = "High"

    return ComplexityResult(
        label=label,
        score=total,
        signals=signals,
        breakdown={
            "files_touched_points": files_pts,
            "layers_crossed_points": layers_pts,
            "schema_changes_points": schema_pts,
            "dependents_points": dependents_pts,
            "missing_tests_risk_points": test_risk_pts,
        },
    )
