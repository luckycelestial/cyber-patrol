import json
from pathlib import Path
from typing import Dict, List

CONFIG_PATH = Path(__file__).resolve().parents[2] / "contracts" / "scoring_config.json"


def load_scoring_config() -> Dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def compute_risk_score(red_flags: List[str]) -> Dict[str, float]:
    """Weighted Payment & Overall Risk % engine."""
    config = load_scoring_config()
    weights = config.get("weights", {})
    unique_flags = list(dict.fromkeys(red_flags))
    raw_score = sum(weights.get(flag, 0) for flag in unique_flags)
    overall_risk = float(min(100, max(0, raw_score)))
    payment_risk = float(
        min(
            100,
            max(
                0,
                weights.get("upi_beneficiary_mismatch", 0)
                if "upi_beneficiary_mismatch" in unique_flags
                else overall_risk * 0.6,
            ),
        )
    )
    return {
        "overall_risk": overall_risk,
        "payment_risk": payment_risk,
    }


def explain_risk_score(red_flags: List[str]) -> Dict[str, object]:
    """Deterministic, explainable breakdown of risk score contributions and threshold tier."""
    config = load_scoring_config()
    weights = config.get("weights", {})
    thresholds = config.get("thresholds", {})
    unique_flags = list(dict.fromkeys(red_flags))
    scores = compute_risk_score(unique_flags)
    overall = scores["overall_risk"]

    contributions = {flag: float(weights.get(flag, 0)) for flag in unique_flags if flag in weights}
    unknown_flags = [flag for flag in unique_flags if flag not in weights]

    if overall >= thresholds.get("high", 80):
        tier = "high"
    elif overall >= thresholds.get("medium", 60):
        tier = "medium"
    elif overall >= thresholds.get("low", 30):
        tier = "low"
    else:
        tier = "minimal"

    return {
        "overall_risk": overall,
        "payment_risk": scores["payment_risk"],
        "risk_tier": tier,
        "contributions": contributions,
        "unknown_flags": unknown_flags,
        "disclaimer": "Heuristic score for investigator prioritization only; does not prove fraud.",
    }
