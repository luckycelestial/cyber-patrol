import re
from typing import List
from contracts.schemas import Indicator, IndicatorType

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
UPI_RE = re.compile(r"\b[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}\b")
PHONE_RE = re.compile(r"(?:\+91[\-\s]?)?[6-9]\d{9}\b")


def extract_indicators(text: str) -> List[Indicator]:
    """Hybrid regex + LLM indicator extraction (regex baseline)."""
    indicators: List[Indicator] = []
    for match in URL_RE.findall(text):
        indicators.append(Indicator(type=IndicatorType.URL, value=match, source="regex"))
    for match in UPI_RE.findall(text):
        indicators.append(Indicator(type=IndicatorType.UPI_ID, value=match, source="regex"))
    for match in PHONE_RE.findall(text):
        indicators.append(Indicator(type=IndicatorType.PHONE, value=match, source="regex"))
    return indicators
