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
    raw_score = sum(weights.get(flag, 0) for flag in red_flags)
    overall_risk = float(min(100, max(0, raw_score)))
    payment_risk = float(min(100, max(0, weights.get("upi_beneficiary_mismatch", 0) if "upi_beneficiary_mismatch" in red_flags else overall_risk * 0.6)))
    return {
        "overall_risk": overall_risk,
        "payment_risk": payment_risk,
    }
