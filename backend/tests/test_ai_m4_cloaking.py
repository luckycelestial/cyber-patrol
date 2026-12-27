"""Level 1 unit tests for backend.ai.cloaking (strictly passive, zero network)."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from backend.ai.cloaking import compare_captures, diff_user_agents
from contracts.schemas import CaptureSnapshot, CloakingResult


REPO_ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = REPO_ROOT / "data" / "fixtures" / "snapshots"


def _load_snapshot(name: str) -> CaptureSnapshot:
    data = json.loads((SNAP_DIR / f"{name}.json").read_text(encoding="utf-8"))
    if data.get("screenshot_path"):
        data["screenshot_path"] = str(REPO_ROOT / data["screenshot_path"])
    return CaptureSnapshot(**data)


def test_cloaked_fixture_detected():
    desk = _load_snapshot("cloaked_desktop")
    mob = _load_snapshot("cloaked_mobile")
    res = compare_captures(desk, mob)
    assert isinstance(res, CloakingResult)
    assert res.cloaking_detected is True
    assert res.features.final_domain_differs is True
    assert res.features.form_diff_score >= 0.4
    assert res.features.payment_diff_score >= 0.4
    assert res.features.redirect_chain_diff_score >= 0.5
    assert len(res.triggered_rules) >= 1
    assert len(res.reasons) >= 1
    assert res.thresholds_used
    assert res.is_recommendation is True


def test_benign_responsive_fixture_not_flagged():
    desk = _load_snapshot("benign_responsive_desktop")
    mob = _load_snapshot("benign_responsive_mobile")
    res = compare_captures(desk, mob)
    assert res.cloaking_detected is False
    assert res.features.final_domain_differs is False
    assert res.features.form_diff_score == 0.0
    assert res.features.payment_diff_score == 0.0
    assert res.features.redirect_chain_diff_score == 0.0
    assert res.is_recommendation is True


def test_layout_text_and_phash_only_never_flag_cloaking(tmp_path):
    # Two drastically different images (high pHash distance)
    img1 = tmp_path / "a.png"
    img2 = tmp_path / "b.png"
    a = np.zeros((128, 128), dtype=np.uint8)
    cv2.rectangle(a, (0, 0), (64, 128), 255, -1)
    rng = np.random.default_rng(42)
    b = rng.integers(0, 256, size=(128, 128), dtype=np.uint8)
    cv2.imwrite(str(img1), a)
    cv2.imwrite(str(img2), b)

    desk = CaptureSnapshot(
        url="https://news.example/",
        final_url="https://news.example/",
        redirect_chain=["https://news.example/"],
        user_agent="desktop",
        html="<div class='grid'><h1>Morning Sports</h1><p>Cricket highlights and scores.</p></div>",
        screenshot_path=str(img1),
    )
    mob = CaptureSnapshot(
        url="https://news.example/",
        final_url="https://news.example/",
        redirect_chain=["https://news.example/"],
        user_agent="mobile",
        html="<section class='stack'><h1>Botany Almanac</h1><p>Alpine moss taxonomy and ferns.</p></section>",
        screenshot_path=str(img2),
    )
    res = compare_captures(desk, mob)
    assert res.cloaking_detected is False
    assert res.features.final_domain_differs is False
    assert res.features.form_diff_score == 0.0
    assert res.features.payment_diff_score == 0.0
    assert res.features.redirect_chain_diff_score == 0.0
    assert res.features.screenshot_phash_distance is not None
    assert res.features.screenshot_phash_distance >= 0


def test_single_ua_sensitive_form_and_payment_signal():
    desk = CaptureSnapshot(
        url="https://shop.example/",
        final_url="https://shop.example/",
        redirect_chain=["https://shop.example/"],
        html="<html><body><p>Regular catalog article.</p></body></html>",
    )
    mob = CaptureSnapshot(
        url="https://shop.example/",
        final_url="https://shop.example/",
        redirect_chain=["https://shop.example/"],
        html=(
            "<html><body><form action='/steal' method='post'>"
            "<input type='password' name='password'><input type='text' name='otp'>"
            "<input type='text' name='cvv'></form>"
            "<a href='upi://pay?pa=bad@ybl'>Pay now via Razorpay</a></body></html>"
        ),
    )
    res = compare_captures(desk, mob)
    assert res.features.form_diff_score >= 0.4
    assert res.features.payment_diff_score >= 0.4


def test_url_normalization_www_scheme_and_trailing_slash():
    desk = CaptureSnapshot(
        url="http://www.example.com/",
        final_url="http://www.example.com/",
        redirect_chain=["http://www.example.com/"],
        html="<html><body><p>Hello world</p></body></html>",
    )
    mob = CaptureSnapshot(
        url="https://example.com",
        final_url="https://example.com",
        redirect_chain=["https://example.com"],
        html="<html><body><p>Hello world</p></body></html>",
    )
    res = compare_captures(desk, mob)
    assert res.features.final_domain_differs is False


def test_missing_screenshot_sets_degraded_without_crash(tmp_path):
    desk = CaptureSnapshot(
        url="https://example.com/",
        final_url="https://example.com/",
        html="<html><body><p>Same</p></body></html>",
        screenshot_path=str(tmp_path / "missing1.png"),
    )
    mob = CaptureSnapshot(
        url="https://example.com/",
        final_url="https://example.com/",
        html="<html><body><p>Same</p></body></html>",
        screenshot_path=str(tmp_path / "missing2.png"),
    )
    res = compare_captures(desk, mob)
    assert res.features.screenshot_phash_distance is None
    assert res.features.screenshot_similarity is None
    assert res.degraded is True
    assert len(res.warnings) >= 1


def test_empty_malformed_huge_html_and_backward_adapter():
    r_empty = compare_captures(
        CaptureSnapshot(url="https://a.example", html=""),
        CaptureSnapshot(url="https://a.example", html=""),
    )
    assert isinstance(r_empty, CloakingResult)
    assert r_empty.cloaking_detected is False

    malformed = "<html><div><form><input name='otp'<div><b>broken"
    huge = "<p>" + ("word " * 100000) + "</p>"
    d = diff_user_agents(malformed, huge)
    assert isinstance(d, dict)
    assert "cloaking_detected" in d
