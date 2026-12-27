"""Level 1 unit tests for backend.ai.qr_decoder (local images only, mocked LLM)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import cv2
import segno

from backend.ai.llm_client import LLMResponse
from backend.ai.qr_decoder import decode_qr, decode_qr_detailed
from contracts.schemas import QRResult


FIXTURES_DIR = Path(__file__).resolve().parents[2] / "data" / "fixtures"
QR_DIR = FIXTURES_DIR / "qr"
QR_GT = json.loads((FIXTURES_DIR / "qr_ground_truth.json").read_text(encoding="utf-8"))


class CountingFakeLLM:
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


def _make_qr_png(tmp_path: Path, name: str, payload: str) -> Path:
    out = tmp_path / name
    segno.make(payload, error="m").save(str(out), scale=6, border=4)
    return out


def test_all_four_qr_fixtures_against_ground_truth():
    never_called_llm = CountingFakeLLM(
        LLMResponse(
            ok=True,
            data={"verdict": "borderline", "reason": "should not be called", "confidence": 0.5},
            raw_text="{}",
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=1.0,
            cache_hit=False,
            degraded=False,
        )
    )

    for fname, gt in QR_GT.items():
        path = str(QR_DIR / fname)
        res = decode_qr_detailed(path, claimed_brand=gt["claimed_brand"], use_llm=True, llm_client=never_called_llm)
        assert isinstance(res, QRResult), fname
        assert res.decoded is True, f"{fname} failed to decode: {res.attempts}"
        assert res.raw_payload == gt["raw_payload"], fname
        assert res.is_upi is gt["is_upi"], fname
        assert res.decode_method is not None, fname
        assert len(res.attempts) >= 1, fname
        assert res.is_recommendation is True, fname
        assert 0.0 <= res.confidence <= 1.0, fname
        assert len(res.reasons) >= 1, fname

        if gt["is_upi"]:
            assert res.pa == gt["pa"], fname
            assert res.pn == gt["pn"], fname
            assert res.am == gt["am"], fname
            assert res.amount_inr == float(gt["am"]), fname
            assert res.mismatch is gt["expected_mismatch"], f"{fname}: got mismatch={res.mismatch} score={res.fuzzy_score}"
            assert isinstance(res.mismatch, bool), fname
            if gt["expected_mismatch"] is True:
                assert res.verdict == "mismatch", fname
                assert res.red_flag is True, fname
                assert any("red flag" in r.lower() or "not proof" in r.lower() for r in res.reasons), fname
            else:
                assert res.verdict == "match", fname
                assert res.red_flag is False, fname
        else:
            assert res.verdict == "not_upi", fname
            assert res.mismatch is None, fname
            assert res.red_flag is False, fname

    # Clear matches/mismatches/non-UPI must NOT escalate to LLM
    assert len(never_called_llm.calls) == 0


def test_backward_compat_decode_qr_returns_real_bool_mismatch():
    gt = QR_GT["qr_upi_mismatch.png"]
    d = decode_qr(str(QR_DIR / "qr_upi_mismatch.png"), claimed_brand=gt["claimed_brand"])
    assert isinstance(d, dict)
    assert d["decoded"] is True
    assert d["mismatch"] is True
    assert isinstance(d["mismatch"], bool)

    gt_ok = QR_GT["qr_upi_match.png"]
    d_ok = decode_qr(str(QR_DIR / "qr_upi_match.png"), claimed_brand=gt_ok["claimed_brand"])
    assert d_ok["mismatch"] is False
    assert isinstance(d_ok["mismatch"], bool)


def test_borderline_escalates_to_llm_and_degrades_when_unavailable(tmp_path):
    # "Demo Bank" vs "DemoBank" lands inside the borderline band [55.0, 81.99]
    qr_path = _make_qr_png(
        tmp_path,
        "borderline.png",
        "upi://pay?pa=deskpay@okaxis&pn=Demo%20Bank&am=100.00&cu=INR",
    )
    brand = "DemoBank"
    det = decode_qr_detailed(str(qr_path), claimed_brand=brand, use_llm=False)
    assert det.decoded is True
    assert det.is_upi is True
    assert det.fuzzy_score is not None and 55.0 <= det.fuzzy_score <= 81.99, f"Unexpected score {det.fuzzy_score}"
    assert det.verdict == "borderline"
    assert det.mismatch is None
    assert det.degraded is True
    assert det.degradation_reason

    fake_llm = CountingFakeLLM(
        LLMResponse(
            ok=True,
            data={"verdict": "mismatch", "reason": "Spacing variant needs officer review", "confidence": 0.72},
            raw_text='{"verdict":"mismatch","reason":"Spacing variant needs officer review","confidence":0.72}',
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=15.0,
            cache_hit=False,
            degraded=False,
        )
    )
    esc = decode_qr_detailed(str(qr_path), claimed_brand=brand, use_llm=True, llm_client=fake_llm)
    assert len(fake_llm.calls) == 1
    assert esc.llm_used is True
    assert esc.verdict == "mismatch"
    assert esc.mismatch is True
    assert esc.red_flag is True

    # Malformed / unavailable LLM response keeps borderline + degraded=True
    bad_llm = CountingFakeLLM(
        LLMResponse(
            ok=False,
            data=None,
            raw_text="bad",
            backend="ollama",
            model="llama3.2:3b",
            latency_ms=2.0,
            cache_hit=False,
            degraded=True,
            degradation_reason="invalid_json",
        )
    )
    deg = decode_qr_detailed(str(qr_path), claimed_brand=brand, use_llm=True, llm_client=bad_llm)
    assert len(bad_llm.calls) == 1
    assert deg.verdict == "borderline"
    assert deg.mismatch is None
    assert deg.degraded is True


def test_uppercase_upi_and_invalid_amount(tmp_path):
    qr_path = _make_qr_png(
        tmp_path,
        "upper.png",
        "UPI://PAY?PA=merchant@ybl&PN=DemoBank&AM=notanumber",
    )
    res = decode_qr_detailed(str(qr_path), claimed_brand="DemoBank", use_llm=False)
    assert res.decoded is True
    assert res.is_upi is True
    assert res.pa == "merchant@ybl"
    assert res.pn == "DemoBank"
    assert res.amount_inr is None
    assert res.mismatch is False


def test_missing_corrupt_and_blank_images_do_not_crash(tmp_path):
    # Missing file
    r_missing = decode_qr_detailed(str(tmp_path / "does_not_exist.png"), use_llm=False)
    assert r_missing.decoded is False
    assert r_missing.is_recommendation is True

    # Corrupt file
    bad = tmp_path / "corrupt.png"
    bad.write_bytes(b"not an image at all")
    r_bad = decode_qr_detailed(str(bad), use_llm=False)
    assert r_bad.decoded is False

    # Blank white image
    blank = tmp_path / "blank.png"
    cv2.imwrite(str(blank), np.full((256, 256, 3), 255, dtype=np.uint8))
    r_blank = decode_qr_detailed(str(blank), use_llm=False)
    assert r_blank.decoded is False
    assert len(r_blank.attempts) >= 1
