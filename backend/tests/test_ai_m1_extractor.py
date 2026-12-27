"""Level 1 unit tests for backend.ai.extractor and backend.ai.ocr (no live network/Ollama)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List

from backend.ai.extractor import (
    extract_from_file,
    extract_from_row,
    extract_indicators,
    extract_indicators_detailed,
)
from backend.ai.llm_client import LLMResponse
from backend.ai.ocr import compute_cer
from contracts.schemas import ExtractionMethod, ExtractionResult, Indicator, IndicatorType


FIXTURES_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures"


class FakeLLMClient:
    def __init__(self, response: LLMResponse):
        self.response = response
        self.calls: List[Dict[str, Any]] = []
        self.backend = response.backend
        self.model = response.model

    def generate_json(self, prompt: str, json_schema: Dict[str, Any], **kwargs) -> LLMResponse:
        self.calls.append({"prompt": prompt, "schema": json_schema, "kwargs": kwargs})
        return self.response

    def is_available(self) -> bool:
        return self.response.ok


def _by_type(indicators: List[Indicator]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for ind in indicators:
        out.setdefault(ind.type.value, []).append(ind.value)
    return out


def test_backward_compat_extract_indicators():
    inds = extract_indicators("Visit https://demobank-kyc-update.example/verify or pay demokyc@okexample call +919000000101")
    assert isinstance(inds, list)
    assert all(isinstance(i, Indicator) for i in inds)
    assert all(i.is_recommendation is True for i in inds)
    types = {i.type for i in inds}
    assert IndicatorType.URL in types
    assert IndicatorType.UPI_ID in types
    assert IndicatorType.PHONE in types


def test_empty_and_whitespace_input():
    r1 = extract_indicators_detailed("", use_llm=False)
    r2 = extract_indicators_detailed("   \n\t  ", use_llm=False)
    assert isinstance(r1, ExtractionResult)
    assert r1.indicators == []
    assert r2.indicators == []
    assert r1.is_recommendation is True


def test_refanging_and_provenance():
    text = (
        "Alert: hxxps://demobank-kyc-update[.]example/verify and "
        "hxxp://fast-loan-approval(dot)example/apply and "
        "h t t p s : / / crypto-double . example / join"
    )
    res = extract_indicators_detailed(text, use_llm=False)
    vals = _by_type(res.indicators)
    urls = vals.get("url", [])
    assert any("demobank-kyc-update.example/verify" in u for u in urls)
    assert any("fast-loan-approval.example/apply" in u for u in urls)
    assert any("crypto-double.example/join" in u for u in urls)

    for ind in res.indicators:
        assert 0.0 <= ind.confidence <= 1.0
        assert ind.is_recommendation is True
        assert ind.method in {ExtractionMethod.REGEX, ExtractionMethod.STRUCTURED_FIELD, ExtractionMethod.LLM, ExtractionMethod.OCR, ExtractionMethod.NLP}
        assert ind.source_span is not None and len(ind.source_span) > 0


def test_tamil_digit_normalisation():
    text = "தொடர்பு எண் +91௯௦௦௦௦௦௦௧௦௫ மற்றும் எண் ௯௦௦௦௦௦௦௧௦௪ பணம் ௧௮௫௦௦ UPI ebbillhelp@ybl"
    res = extract_indicators_detailed(text, use_llm=False)
    vals = _by_type(res.indicators)
    phones = vals.get("phone", [])
    assert any("9000000105" in p for p in phones)
    assert any("9000000104" in p for p in phones)
    assert "ebbillhelp@ybl" in vals.get("upi_id", [])
    # Raw Tamil digits must remain traceable in raw_value or source_span
    phone_inds = [i for i in res.indicators if i.type == IndicatorType.PHONE]
    assert any(("௯" in (i.raw_value or "")) or ("௯" in (i.source_span or "")) for i in phone_inds)


def test_upi_vs_email_separation():
    text = (
        "Email alert@demobank-kyc-update.example or desk@library.example or user@gmail.com. "
        "Pay UPI demokyc@okexample, ebbillhelp@ybl, taskpay99@ibl."
    )
    res = extract_indicators_detailed(text, use_llm=False)
    vals = _by_type(res.indicators)
    emails = set(vals.get("email", []))
    upis = set(vals.get("upi_id", []))

    assert "alert@demobank-kyc-update.example" in emails
    assert "desk@library.example" in emails
    assert "user@gmail.com" in emails

    assert "demokyc@okexample" in upis
    assert "ebbillhelp@ybl" in upis
    assert "taskpay99@ibl" in upis

    # Emails MUST NEVER leak into UPI IDs (e.g., user@gmail)
    assert not any(u.startswith("user@gmail") for u in upis)
    assert not any(u.startswith("desk@library") for u in upis)
    assert not any(u.startswith("alert@demobank-kyc-update") for u in upis)
    # UPI handles MUST NEVER leak into emails
    assert "demokyc@okexample" not in emails
    assert "ebbillhelp@ybl" not in emails


def test_domains_typosquats_channels_and_filenames_excluded():
    text = (
        "Clone shop arnazon-deals.example and ind1apost-track.example. "
        "Ignore local files report.pdf and index.html. "
        "Telegram t.me/double_profits_demo or @demobank_kyc_bot. "
        "WhatsApp wa.me/919000000102."
    )
    res = extract_indicators_detailed(text, use_llm=False)
    vals = _by_type(res.indicators)
    domains = set(vals.get("domain", []))
    assert "arnazon-deals.example" in domains
    assert "ind1apost-track.example" in domains
    assert "report.pdf" not in domains
    assert "index.html" not in domains

    telegrams = set(vals.get("telegram", []))
    assert any("double_profits_demo" in t for t in telegrams)
    assert any("demobank_kyc_bot" in t for t in telegrams)

    whatsapps = set(vals.get("whatsapp", []))
    assert any("919000000102" in w for w in whatsapps)


def test_huge_input_regex_runs_full_and_llm_prompt_truncated():
    padding = "normal benign filler sentence. " * 4000  # > 120k chars
    text = f"Start https://first-hit.example/a {padding} End pay tailpay@ybl"
    fake = FakeLLMClient(
        LLMResponse(
            ok=True,
            data={"indicators": []},
            raw_text='{"indicators":[]}',
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=5.0,
            cache_hit=False,
            degraded=False,
        )
    )
    res = extract_indicators_detailed(text, use_llm=True, llm_client=fake)
    vals = _by_type(res.indicators)
    assert any("first-hit.example" in u for u in vals.get("url", []))
    assert "tailpay@ybl" in vals.get("upi_id", [])
    assert len(fake.calls) == 1
    assert len(fake.calls[0]["prompt"]) < len(text)


def test_llm_never_overrides_regex_and_rejects_invalid_candidates():
    text = "Pay demokyc@okexample or report at https://demobank-kyc-update.example/verify"
    fake = FakeLLMClient(
        LLMResponse(
            ok=True,
            data={
                "indicators": [
                    # Conflict with regex UPI — regex must win
                    {"type": "upi_id", "value": "demokyc@okexample", "raw_value": "demokyc@okexample", "confidence": 0.1},
                    # Invalid UPI candidate — must be rejected
                    {"type": "upi_id", "value": "not-a-valid-upi", "raw_value": "not-a-valid-upi", "confidence": 0.9},
                    # Invalid URL candidate — must be rejected
                    {"type": "url", "value": "htp://bad url with spaces", "raw_value": "bad", "confidence": 0.9},
                ]
            },
            raw_text="{}",
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=10.0,
            cache_hit=False,
            degraded=False,
        )
    )
    res = extract_indicators_detailed(text, use_llm=True, llm_client=fake)
    upi_hits = [i for i in res.indicators if i.type == IndicatorType.UPI_ID and i.value == "demokyc@okexample"]
    assert len(upi_hits) == 1
    assert upi_hits[0].method == ExtractionMethod.REGEX
    assert upi_hits[0].confidence > 0.5
    assert len(res.rejected_llm_candidates) >= 2
    assert res.llm_used is True
    assert "ollama" in (res.llm_model or "")


def test_llm_unavailable_or_malformed_degrades_gracefully():
    text = "Contact +919000000101 and pay demokyc@okexample"
    fake_down = FakeLLMClient(
        LLMResponse(
            ok=False,
            data=None,
            raw_text="",
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=2.0,
            cache_hit=False,
            degraded=True,
            degradation_reason="connection_error",
            error="Connection refused",
        )
    )
    res = extract_indicators_detailed(text, use_llm=True, llm_client=fake_down)
    assert res.degraded is True
    assert res.degradation_reason
    vals = _by_type(res.indicators)
    assert "demokyc@okexample" in vals.get("upi_id", [])
    assert any("9000000101" in p for p in vals.get("phone", []))


def test_extract_from_row_and_csv_file():
    csv_path = FIXTURES_DIR / "ncrp_synthetic.csv"
    with csv_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    r0 = extract_from_row(rows[0], use_llm=False)
    vals = _by_type(r0.indicators)
    assert "demokyc@okexample" in vals.get("upi_id", [])
    assert any("demobank-kyc-update.example" in u for u in vals.get("url", []))
    assert "alert@demobank-kyc-update.example" in vals.get("email", [])

    all_res = extract_from_file(str(csv_path), use_llm=False)
    assert len(all_res) == len(rows)


def test_ocr_cer_helper():
    assert compute_cer("hello", "hello") == 0.0
    assert abs(compute_cer("abcd", "abxd") - 0.25) < 1e-6
    assert compute_cer("", "") == 0.0
    assert compute_cer("", "abc") >= 1.0
