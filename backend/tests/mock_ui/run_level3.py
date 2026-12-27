"""Level 3 Playwright officer-flow test runner against the MOCK OFFICER UI.

Starts mock_ui.app on a free localhost port, drives all 5 officer scenarios in
headless Chromium, captures screenshots + console/network errors, and stops
the server cleanly.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import uvicorn
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EVAL_DIR = REPO_ROOT / "data" / "evidence" / "eval_results"
DEFAULT_SHOT_DIR = EVAL_DIR / "screenshots"
FIXTURES_DIR = REPO_ROOT / "data" / "fixtures"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_level3(
    *,
    shot_dir: Path | None = None,
    report_path: Path | None = None,
) -> Dict[str, Any]:
    SHOT_DIR = shot_dir or Path(os.getenv("LEVEL3_SHOT_DIR", str(DEFAULT_SHOT_DIR)))
    OUT_PATH = report_path or Path(os.getenv("LEVEL3_REPORT_PATH", str(EVAL_DIR / "level3_playwright.json")))
    shot_label = SHOT_DIR.name
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    fb_store = EVAL_DIR / "mock_ui_feedback_store.json"
    if fb_store.exists():
        fb_store.unlink()
    os.environ["MOCK_UI_FEEDBACK_STORE"] = str(fb_store)

    from backend.tests.mock_ui.app import app

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}/"
    # Wait for server socket
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)

    console_errors: List[str] = []
    network_errors: List[str] = []
    network_log: List[Dict[str, Any]] = []
    scenarios: Dict[str, Any] = {}
    api_key = os.getenv("GROQ_API_KEY", "").strip()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on("requestfailed", lambda req: network_errors.append(f"{req.method} {req.url}: {req.failure}"))
            page.on(
                "response",
                lambda resp: (
                    network_errors.append(f"HTTP {resp.status} {resp.url}") if resp.status >= 400 else None,
                    network_log.append(
                        {
                            "method": resp.request.method,
                            "url": resp.url,
                            "status": resp.status,
                            "headers_redacted": {
                                k: ("[REDACTED]" if k.lower() in {"authorization", "cookie", "set-cookie"} else v)
                                for k, v in resp.request.headers.items()
                            },
                        }
                    ),
                ),
            )

            page.goto(url, wait_until="networkidle")
            wm = page.locator("#mock-watermark").inner_text()
            assert "MOCK OFFICER UI" in wm
            cloud_banner_visible = page.locator("#cloud-banner").is_visible()
            cloud_banner_text = page.locator("#cloud-banner").inner_text() if cloud_banner_visible else ""
            if os.getenv("LLM_BACKEND", "ollama").strip().lower() == "groq":
                page.screenshot(path=str(SHOT_DIR / "step6_cloud_dev_only_banner.png"), full_page=False)
                scenarios["6_cloud_dev_only_indicator"] = {
                    "passed": cloud_banner_visible and ("CLOUD LLM - DEV ONLY" in cloud_banner_text),
                    "banner_visible": cloud_banner_visible,
                    "banner_text": cloud_banner_text,
                    "screenshot": f"{shot_label}/step6_cloud_dev_only_banner.png",
                }

            # Scenario 1: Upload ncrp_synthetic.csv & verify provenance columns
            page.set_input_files("#csv-input", str(FIXTURES_DIR / "ncrp_synthetic.csv"))
            page.click("#btn-upload")
            page.wait_for_selector("#upload-results table tbody tr", timeout=180000)
            row_count = page.locator("#upload-results table tbody tr").count()
            header_text = page.locator("#upload-results table thead").inner_text()
            upload_status_text = page.locator("#upload-status").inner_text()
            page.screenshot(path=str(SHOT_DIR / "step1_upload_provenance.png"), full_page=True)
            scenarios["1_upload_csv_provenance"] = {
                "passed": row_count > 10 and "Method" in header_text and "Source Span" in header_text and "Confidence" in header_text,
                "indicator_rows": row_count,
                "upload_status": upload_status_text,
                "screenshot": f"{shot_label}/step1_upload_provenance.png",
            }

            # Scenario 5 pre-check: notice button MUST be disabled before officer review
            notice_disabled_before = page.locator("#btn-notice").is_disabled()

            # Scenario 2: Open SYN-2026-0001 -> classification, taxonomy, QR mismatch
            page.click("#btn-open-case")
            page.wait_for_selector("#case-details table tbody tr", timeout=180000)
            case_text = page.locator("#case-details").inner_text()
            notice_disabled_after_open = page.locator("#btn-notice").is_disabled()
            page.screenshot(path=str(SHOT_DIR / "step2_case_classification_qr.png"), full_page=True)
            scenarios["2_case_syn_2026_0001_qr"] = {
                "passed": ("M2 Classification" in case_text) and ("qr_upi_mismatch.png" in case_text) and ("mismatch" in case_text.lower()) and ("Taxonomy Question" in case_text),
                "has_fraud_type": "Fraud Type:" in case_text,
                "has_qr_mismatch": "mismatch" in case_text.lower(),
                "screenshot": f"{shot_label}/step2_case_classification_qr.png",
            }

            # Scenario 3: Desktop vs mobile cloaking comparison
            page.click("#btn-load-cloaking")
            page.wait_for_selector("#cloaking-details h3", timeout=30000)
            clk_text = page.locator("#cloaking-details").inner_text()
            page.screenshot(path=str(SHOT_DIR / "step3_cloaking_comparison.png"), full_page=True)
            scenarios["3_cloaking_comparison"] = {
                "passed": ("CLOAKING DETECTED" in clk_text) and ("BENIGN / CONSISTENT" in clk_text),
                "screenshot": f"{shot_label}/step3_cloaking_comparison.png",
            }

            # Scenario 4: Mark demokyc@okexample Confirmed Fraud & library.example False Positive
            page.click("#btn-mark-fraud")
            page.wait_for_function("document.getElementById('feedback-status').innerText.includes('demokyc@okexample') || document.getElementById('feedback-status').innerText.includes('verified_fraud')", timeout=15000)
            page.click("#btn-mark-fp")
            page.wait_for_function("document.getElementById('feedback-status').innerText.includes('false_positive')", timeout=15000)
            fb_text = page.locator("#feedback-results").inner_text()
            fb_status_text = page.locator("#feedback-status").inner_text()
            notice_disabled_after_review = page.locator("#btn-notice").is_disabled()
            page.screenshot(path=str(SHOT_DIR / "step4_feedback_and_notice_unlock.png"), full_page=True)
            scenarios["4_feedback_update_retrieval"] = {
                "passed": ("demokyc@okexample" in fb_text) and ("library.example" in fb_text) and ("Store count:" in fb_status_text),
                "feedback_status": fb_status_text,
                "store_exists": fb_store.exists(),
                "screenshot": f"{shot_label}/step4_feedback_and_notice_unlock.png",
            }

            # Scenario 5: Section 79(3)(b) notice button locked before review, unlocked after
            page.screenshot(path=str(SHOT_DIR / "step5_notice_unlocked_after_review.png"), full_page=False)
            scenarios["5_notice_button_gated"] = {
                "passed": (notice_disabled_before is True) and (notice_disabled_after_open is True) and (notice_disabled_after_review is False),
                "disabled_before_open": notice_disabled_before,
                "disabled_after_open_before_review": notice_disabled_after_open,
                "disabled_after_review": notice_disabled_after_review,
                "screenshot": f"{shot_label}/step5_notice_unlocked_after_review.png",
            }

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)

    serialized_net = json.dumps(network_log)
    secret_in_network_log = (bool(api_key) and api_key in serialized_net) or ("gsk_" in serialized_net)

    out = {
        "ui_type": "MOCK OFFICER UI - Members 2/3 UIs not yet integrated",
        "llm_backend": os.getenv("LLM_BACKEND", "ollama").strip().lower(),
        "real_nextjs_frontend_status": "placeholder_skeleton_only (page.tsx, upload/page.tsx, verify/page.tsx, NoticeModal.tsx, CloakingDiff.tsx are static stubs; lib/api.ts lacks extended IndicatorType/provenance fields)",
        "scenarios": scenarios,
        "all_passed": all(s["passed"] for s in scenarios.values()),
        "console_errors": console_errors,
        "network_errors": network_errors,
        "network_request_count": len(network_log),
        "secret_in_network_log": secret_in_network_log,
    }
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved Level 3 report to {OUT_PATH}")
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    run_level3()
