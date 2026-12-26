from typing import Dict


def classify_fraud(narrative: str, indicators: list) -> Dict[str, str]:
    """Local LLM fraud-type classification + explanation stub."""
    lower = narrative.lower()
    if "kyc" in lower:
        fraud_type = "kyc_phishing"
    elif "loan" in lower:
        fraud_type = "fake_loan_app"
    else:
        fraud_type = "suspected_scam"
    return {
        "fraud_type": fraud_type,
        "explanation": f"Classified as {fraud_type} based on {len(indicators)} extracted indicator(s).",
    }
