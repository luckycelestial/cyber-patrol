from backend.ai.extractor import extract_indicators
from backend.core.scorer import compute_risk_score


def test_extract_indicators_smoke():
    inds = extract_indicators("Pay at https://example.in or scam@okaxis or +919876543210")
    types = {i.type.value for i in inds}
    assert "url" in types
    assert "upi_id" in types
    assert "phone" in types


def test_risk_scorer_smoke():
    score = compute_risk_score(["blacklist_hit", "cloaking_detected"])
    assert score["overall_risk"] == 55.0
