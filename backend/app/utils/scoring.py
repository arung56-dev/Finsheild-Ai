from typing import Any

from app.detection_config import get_detection_config


def classify_risk(score: float) -> str:
    """Map numeric risk score [0, 100] to standardized FinShield AI risk tier."""
    tiers = get_detection_config().risk_tiers
    s = max(0.0, min(100.0, float(score)))
    if s >= tiers.critical_min:
        return "Critical"
    if s >= tiers.high_min:
        return "High"
    if s >= tiers.medium_min:
        return "Medium"
    return "Low"


def clamp_score(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, float(value))), 2)


def build_explanation(
    summary: str,
    observed_facts: list[str],
    anomalies_detected: list[str],
    inferences: list[str],
    contributing_factors: list[dict[str, Any]],
    recommended_actions: list[str],
    uncertainty_notes: list[str] | None = None,
) -> dict[str, Any]:
    """Build structured, explainable AI assessment distinguishing facts from inferences."""
    return {
        "summary": summary,
        "observed_facts": observed_facts,
        "anomalies_detected": anomalies_detected,
        "inferences": inferences,
        "contributing_factors": contributing_factors,
        "recommended_actions": recommended_actions,
        "uncertainty_notes": uncertainty_notes or [],
        "disclaimer": (
            "Assessment reflects algorithmic risk indicators and simulated/observed telemetry "
            "requiring human investigator review—not confirmed criminal activity."
        ),
    }
