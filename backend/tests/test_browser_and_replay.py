"""Smoke tests for Obscura + Rustwright browser stack, Offline Replay Mode, and APScheduler monitor."""

import asyncio
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core.browsers import capture, capture_chromium, fetch_first_pass
from backend.core.browsers.common import classify_failure, normalize_url
from backend.core.db import get_connection, init_db
from backend.core.monitor import scan_target


def test_normalize_obfuscated_url():
    assert normalize_url("hxxps://sbi-kyc-update[.]xyz") == "https://sbi-kyc-update.xyz"


def test_error_classification_codes():
    assert classify_failure(403, "") == "ACCESS_DENIED"
    assert classify_failure(401, "") == "LOGIN_REQUIRED"
    assert classify_failure(451, "") == "GEO_BLOCKED"
    assert classify_failure(200, "<div class='cf-turnstile'>Verify you are human</div>") == "CAPTCHA_PROTECTED"
    assert classify_failure(200, "<h1>This account has been suspended</h1>") == "ACCOUNT_SUSPENDED"
    assert classify_failure(200, "<p>This domain has expired</p>") == "DOMAIN_EXPIRED"
    assert classify_failure(None, exc=TimeoutError("Read timed out")) == "TIMEOUT"
    assert classify_failure(None, exc=OSError("Name or service not known")) == "DNS_FAILURE"


def test_offline_replay_obscura_and_cloaking(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")

    # 1. Obfuscated URL
    res_sbi = asyncio.run(fetch_first_pass("hxxps://sbi-kyc-update[.]xyz"))
    assert res_sbi["offline_replay"] is True
    assert res_sbi["status_code"] == 200
    assert "sbikyc.verify@okaxis" in res_sbi["html"]

    # 2. Dead domain -> DNS_FAILURE
    res_dead = asyncio.run(fetch_first_pass("https://expired-loan-portal-9912.invalid"))
    assert res_dead["error_code"] == "DNS_FAILURE"

    # 3. Cloaked site: desktop vs mobile diff
    desktop = asyncio.run(fetch_first_pass("https://quick-rewards-blog.online", profile="desktop"))
    mobile = asyncio.run(fetch_first_pass("https://quick-rewards-blog.online", profile="mobile"))
    assert "Lifestyle Tips Blog" in desktop["title"]
    assert "Reward Points Cashout" in mobile["title"]
    assert desktop["html"] != mobile["html"]


def test_offline_replay_rustwright_snapshot(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")
    res = asyncio.run(capture("https://zerodha-pro-returns.top", profile="desktop"))
    assert res["offline_replay"] is True
    assert res["screenshot_path"]
    assert Path(res["screenshot_path"]).exists()


def test_live_rustwright_capture_and_evidence_integrity(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")
    res = asyncio.run(
        capture_chromium(
            "data:text/html,<title>Passive%20Check</title><h1>OK</h1>",
            headed=False,
            profile="desktop",
            evidence_dir=tmp_path,
        )
    )
    assert res["engine"] == "rustwright"
    assert res["title"] == "Passive Check"
    png = Path(res["screenshot_path"])
    html = Path(res["html_path"])
    manifest = Path(res["manifest_path"])
    assert png.exists() and png.stat().st_size > 0
    assert html.exists() and "Passive Check" in html.read_text(encoding="utf-8")
    assert manifest.exists()
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    assert len(manifest_data["artifacts"]) == 2
    assert (png.stat().st_mode & 0o777) == 0o444


def test_monitor_scan_and_rescan_endpoint(tmp_path, monkeypatch):
    db_file = tmp_path / "test_patrol.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")
    # Rebind module-level DB_PATH for isolated test
    import backend.core.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)

    init_db()
    first = asyncio.run(scan_target("sbi-kyc-update.xyz", "https://sbi-kyc-update.xyz"))
    assert first["status_code"] == 200

    # Simulate a status change in DB and re-scan to verify alert emission
    with get_connection() as conn:
        conn.execute("UPDATE monitored_targets SET last_status = 503 WHERE target_id = ?", ("sbi-kyc-update.xyz",))
    second = asyncio.run(scan_target("sbi-kyc-update.xyz", "https://sbi-kyc-update.xyz"))
    assert any(a["alert_type"] == "HTTP_STATUS_CHANGE" for a in second["alerts_emitted"])

    with TestClient(app) as client:
        resp = client.post("/api/monitor/rescan")
        assert resp.status_code == 200
        assert resp.json()["rescanned"] >= 1
        alerts_resp = client.get("/api/monitor/alerts")
        assert alerts_resp.status_code == 200
        assert len(alerts_resp.json()["alerts"]) >= 1
