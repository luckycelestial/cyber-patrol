"""Level 1 unit tests for backend.ai.classifier (zero live network or Ollama)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from backend.ai.classifier import classify_fraud, classify_fraud_detailed
from backend.ai.llm_client import LLMResponse
from contracts.schemas import ClassificationResult, Indicator, IndicatorType


TAXONOMY_PATH = Path(__file__).resolve().parents[2] / "contracts" / "fraud_taxonomy.json"
TAXONOMY = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
ALL_Q_IDS = [q["id"] for q in TAXONOMY["taxonomy_questions"]]


class FakeClassifierLLM:
    """Returns brand response on first call and classify response on second call."""

    def __init__(self, responses: List[LLMResponse]):
        self.responses = list(responses)
        self.calls: List[Dict[str, Any]] = []
        self.backend = responses[0].backend if responses else "ollama"
        self.model = responses[0].model if responses else "llama3.2:3b"

    def generate_json(self, prompt: str, json_schema: Dict[str, Any], **kwargs) -> LLMResponse:
        self.calls.append({"prompt": prompt, "schema": json_schema, "kwargs": kwargs})
        idx = min(len(self.calls) - 1, len(self.responses) - 1)
        return self.responses[idx]

    def is_available(self) -> bool:
        return True


def _ok_resp(data: Dict[str, Any]) -> LLMResponse:
    return LLMResponse(
        ok=True,
        data=data,
        raw_text=json.dumps(data),
        backend="ollama",
        model="llama3.2:3b",
        latency_ms=10.0,
        cache_hit=False,
        degraded=False,
    )


def _degraded_resp(reason: str = "connection_error") -> LLMResponse:
    return LLMResponse(
        ok=False,
        data=None,
        raw_text="",
        backend="ollama",
        model="llama3.2:3b",
        latency_ms=2.0,
        cache_hit=False,
        degraded=True,
        degradation_reason=reason,
        error=reason,
    )


def _answers_payload(yes_ids: List[str], evidence_map: Dict[str, List[str]] | None = None) -> List[Dict[str, Any]]:
    evidence_map = evidence_map or {}
    out = []
    for q in TAXONOMY["taxonomy_questions"]:
        qid = q["id"]
        is_yes = qid in yes_ids
        out.append(
            {
                "question_id": qid,
                "answer": is_yes,
                "evidence": evidence_map.get(qid, []),
                "reason": "matched evidence" if is_yes else "no evidence",
                "confidence": 0.85 if is_yes else 0.75,
            }
        )
    return out


def test_backward_compat_classify_fraud():
    inds = [
        Indicator(type=IndicatorType.URL, value="https://demobank-kyc-update.example/verify"),
        Indicator(type=IndicatorType.UPI_ID, value="demokyc@okexample"),
    ]
    res = classify_fraud("DemoBank KYC update OTP urgent", inds)
    assert isinstance(res, dict)
    assert "fraud_type" in res
    assert "explanation" in res


def test_empty_input_triggers_fallback():
    fake = FakeClassifierLLM([_degraded_resp("empty_input")])
    res = classify_fraud_detailed("", [], llm_client=fake)
    assert isinstance(res, ClassificationResult)
    assert res.fraud_type == "Suspicious - category undetermined"
    assert res.fallback_triggered is True
    assert res.is_recommendation is True


def test_huge_input_bounded_prompt_no_crash():
    big = ("DemoBank KYC OTP urgent pay demokyc@okexample. " * 3000)
    fake = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": "DemoBank", "evidence": ["DemoBank"]}),
            _ok_resp(
                {
                    "website_type": "banking_portal",
                    "suggested_fraud_type": "kyc_phishing",
                    "confidence": 0.8,
                    "reasoning": "Urgent KYC request",
                    "key_indicators": ["demokyc@okexample"],
                    "supporting_evidence": ["DemoBank KYC OTP"],
                    "taxonomy_answers": _answers_payload(
                        ["impersonates_authority_or_bank", "requests_credentials", "requests_payment"]
                    ),
                }
            ),
        ]
    )
    res = classify_fraud_detailed(big, [], llm_client=fake)
    assert isinstance(res, ClassificationResult)
    assert all(len(c["prompt"]) < len(big) for c in fake.calls)


def test_kyc_phishing_happy_path_brand_mismatch_and_grounding():
    narrative = (
        "Victim received SMS claiming DemoBank account will be blocked today unless KYC is updated "
        "at https://demobank-kyc-update.example/verify. Scammer requested OTP and Rs 45000 via UPI demokyc@okexample."
    )
    inds = [
        Indicator(type=IndicatorType.URL, value="https://demobank-kyc-update.example/verify"),
        Indicator(type=IndicatorType.DOMAIN, value="demobank-kyc-update.example"),
        Indicator(type=IndicatorType.UPI_ID, value="demokyc@okexample"),
    ]
    hallucinated_quote = "victim transferred 999999 bitcoin to phantom-wallet-xyz.example"
    fake = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": "DemoBank", "evidence": ["DemoBank account"]}),
            _ok_resp(
                {
                    "website_type": "banking_portal",
                    "suggested_fraud_type": "kyc_phishing",
                    "confidence": 0.9,
                    "reasoning": "Impersonates DemoBank and requests OTP and upfront payment.",
                    "key_indicators": ["demobank-kyc-update.example", "demokyc@okexample"],
                    "supporting_evidence": ["requested OTP", hallucinated_quote],
                    "taxonomy_answers": _answers_payload(
                        [
                            "requests_credentials",
                            "requests_payment",
                            "uses_urgency_or_threat",
                            "impersonates_authority_or_bank",
                            "domain_brand_mismatch",
                        ],
                        evidence_map={"requests_credentials": ["requested OTP", hallucinated_quote]},
                    ),
                }
            ),
        ]
    )
    res = classify_fraud_detailed(
        narrative,
        inds,
        few_shot_examples=[{"example_id": "FB-001", "decision": "verified_fraud", "narrative": "DemoBank KYC"}],
        llm_client=fake,
    )
    assert res.fraud_type == "kyc_phishing"
    assert res.claimed_brand == "DemoBank"
    assert res.brand_domain_match is False
    assert {a.question_id for a in res.taxonomy_answers} == set(ALL_Q_IDS)
    assert len(res.flag_keys) > 0
    assert len(res.red_flags) > 0
    assert res.llm_used is True
    assert "ollama" in (res.llm_model or "")
    assert "FB-001" in res.few_shot_example_ids
    assert res.is_recommendation is True
    # Grounding guard: hallucinated quote must be filtered out from supporting_evidence
    assert all(hallucinated_quote not in e for e in res.supporting_evidence)


def test_typosquat_brand_domain_mismatch():
    fake = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": "India Post", "evidence": ["India Post"]}),
            _ok_resp(
                {
                    "website_type": "courier_tracking",
                    "confidence": 0.85,
                    "reasoning": "Fake courier customs hold",
                    "key_indicators": ["ind1apost-track.example"],
                    "supporting_evidence": ["India Post"],
                    "taxonomy_answers": _answers_payload(
                        ["impersonates_authority_or_bank", "uses_urgency_or_threat", "requests_payment"]
                    ),
                }
            ),
        ]
    )
    res = classify_fraud_detailed(
        "India Post parcel customs hold pay fee at https://ind1apost-track.example/customs",
        [Indicator(type=IndicatorType.DOMAIN, value="ind1apost-track.example")],
        llm_client=fake,
    )
    assert res.brand_domain_match is False


def test_fallback_on_low_confidence():
    fake = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": None, "evidence": []}),
            _ok_resp(
                {
                    "website_type": "undetermined",
                    "suggested_fraud_type": "kyc_phishing",
                    "confidence": 0.25,
                    "reasoning": "Unclear message",
                    "key_indicators": [],
                    "supporting_evidence": [],
                    "taxonomy_answers": _answers_payload(["requests_payment"]),
                }
            ),
        ]
    )
    res = classify_fraud_detailed("Please check this link https://mystery-link.example/page", [], llm_client=fake)
    assert res.fraud_type == "Suspicious - category undetermined"
    assert res.fallback_triggered is True
    assert res.fallback_reason


def test_fallback_on_minimal_answers_and_conflicting_benign_flags():
    # Minimal evidence (no yes answers)
    fake_min = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": None, "evidence": []}),
            _ok_resp(
                {
                    "website_type": "undetermined",
                    "confidence": 0.8,
                    "reasoning": "No strong signals",
                    "key_indicators": [],
                    "supporting_evidence": [],
                    "taxonomy_answers": _answers_payload([]),
                }
            ),
        ]
    )
    r_min = classify_fraud_detailed("Received https://mystery-link.example/page", [], llm_client=fake_min)
    assert r_min.fraud_type == "Suspicious - category undetermined"
    assert r_min.fallback_triggered is True

    # Conflicting answers: benign_informational_context + requests_credentials
    fake_conflict = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": None, "evidence": []}),
            _ok_resp(
                {
                    "website_type": "informational_site",
                    "confidence": 0.8,
                    "reasoning": "Contradictory",
                    "key_indicators": [],
                    "supporting_evidence": [],
                    "taxonomy_answers": _answers_payload(
                        ["benign_informational_context", "requests_credentials"]
                    ),
                }
            ),
        ]
    )
    r_conflict = classify_fraud_detailed("Public hours page asking for OTP", [], llm_client=fake_conflict)
    assert r_conflict.fraud_type == "Suspicious - category undetermined"
    assert r_conflict.fallback_triggered is True


def test_benign_site_not_flagged_as_fraud():
    fake = FakeClassifierLLM(
        [
            _ok_resp({"claimed_brand": "Public Library", "evidence": ["public library"]}),
            _ok_resp(
                {
                    "website_type": "informational_site",
                    "suggested_fraud_type": "benign_legitimate",
                    "confidence": 0.88,
                    "reasoning": "Strict informational library timings page.",
                    "key_indicators": [],
                    "supporting_evidence": ["public library timings"],
                    "taxonomy_answers": _answers_payload(["benign_informational_context"]),
                }
            ),
        ]
    )
    res = classify_fraud_detailed(
        "Page only lists public library timings and contact email desk@library.example. No login form, no payment request.",
        [Indicator(type=IndicatorType.DOMAIN, value="support.library.example")],
        llm_client=fake,
    )
    assert res.fraud_type == "benign_legitimate"
    assert res.fallback_triggered is False


def test_llm_unavailable_degrades_to_heuristics():
    fake = FakeClassifierLLM([_degraded_resp("connection_error")])
    res = classify_fraud_detailed(
        "Urgent DemoBank account blocked today! Enter OTP and pay Rs 15000 to demokyc@okexample at https://demobank-kyc-update.example/verify",
        [
            Indicator(type=IndicatorType.DOMAIN, value="demobank-kyc-update.example"),
            Indicator(type=IndicatorType.UPI_ID, value="demokyc@okexample"),
        ],
        llm_client=fake,
    )
    assert res.degraded is True
    assert res.degradation_reason
    assert len(res.taxonomy_answers) == len(ALL_Q_IDS)
    assert res.is_recommendation is True
    assert 0.0 <= res.confidence <= 1.0
