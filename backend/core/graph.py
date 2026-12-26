from typing import Any, Dict
from backend.ai.extractor import extract_indicators
from backend.ai.classifier import classify_fraud
from backend.core.scorer import compute_risk_score


def run_triage_pipeline(complaint_id: str, narrative: str) -> Dict[str, Any]:
    """LangGraph-style triage pipeline tying extraction, intel, and scoring together."""
    indicators = extract_indicators(narrative)
    classification = classify_fraud(narrative, indicators)
    risk = compute_risk_score(red_flags=[])
    return {
        "complaint_id": complaint_id,
        "indicators": [ind.model_dump() for ind in indicators],
        "classification": classification,
        "risk": risk,
    }
