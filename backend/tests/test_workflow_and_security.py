"""End-to-end API workflow, evidence verification, clustering, and security tests."""

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core import db, monitor
from backend.core.browsers import capture_chromium, fetch_first_pass
from backend.core.browsers.common import validate_public_http_url
from backend.core.evidence import create_evidence_manifest, sha256_bytes, verify_evidence_manifest


def _setup_isolated_env(tmp_path, monkeypatch):
    test_db = tmp_path / "isolated_patrol.db"
    evidence_dir = tmp_path / "evidence"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setenv("DB_PATH", str(test_db))
    monkeypatch.setenv("EVIDENCE_DIR", str(evidence_dir))
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")
    db.init_db()
    return test_db, evidence_dir


def test_end_to_end_upload_verify_cluster_and_notice_gate(tmp_path, monkeypatch):
    _test_db, evidence_dir = _setup_isolated_env(tmp_path, monkeypatch)

    conn = db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                ("upi_id", "sharedscam@okaxis"),
            )
    finally:
        conn.close()

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}

        # 1. Submit two related complaints and one unrelated complaint
        c1 = {
            "id": "E2E-001",
            "source": "ncrp",
            "narrative": "Urgent KYC freeze SMS, pay sharedscam@okaxis",
            "amount_inr": 15000,
        }
        c2 = {
            "id": "E2E-002",
            "source": "manual",
            "narrative": "Second report mentioning sharedscam@okaxis and instant loan fee",
            "amount_inr": 8000,
        }
        c3 = {
            "id": "E2E-003",
            "source": "manual",
            "narrative": "Unrelated report mentioning benign@example",
            "amount_inr": 500,
        }

        r1 = client.post("/api/upload/", json=c1)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["status"] == "pending"
        assert d1["red_flags"] == ["blacklist_hit"]
        assert d1["risk"]["overall_risk"] == 35.0
        assert d1["classification"]["fraud_type"] == "kyc_phishing"

        assert client.post("/api/upload/", json=c2).status_code == 200
        assert client.post("/api/upload/", json=c3).status_code == 200

        # 2. List & detail endpoints
        listing = client.get("/api/upload/")
        assert listing.status_code == 200
        assert listing.json()["count"] == 3

        detail = client.get("/api/upload/E2E-001")
        assert detail.status_code == 200
        assert detail.json()["complaint_id"] == "E2E-001"
        assert len(detail.json()["indicators"]) == 1
        assert client.get("/api/upload/DOES-NOT-EXIST").status_code == 404

        # 3. Clustering links E2E-001 and E2E-002 only on shared upi_id
        clusters = client.get("/api/clusters/")
        assert clusters.status_code == 200
        cl_data = clusters.json()
        assert cl_data["summary"]["total_nodes"] == 3
        assert cl_data["summary"]["total_edges"] == 1
        assert cl_data["summary"]["total_clusters"] == 1
        assert cl_data["edges"][0]["source"] == "E2E-001"
        assert cl_data["edges"][0]["target"] == "E2E-002"
        assert "sharedscam@okaxis" in cl_data["edges"][0]["reason"]

        # 4. Draft notice blocked before officer approval
        blocked = client.post(
            "/api/notices/",
            json={
                "notice_id": "N-001",
                "target_id": "E2E-001",
                "recipient": "abuse@example.invalid",
                "evidence_hash": "abc123",
            },
        )
        assert blocked.status_code == 409

        # 5. Officer sets needs_review -> still blocked
        v_rev = client.post(
            "/api/verify/",
            json={"target_id": "E2E-001", "status": "needs_review", "analyst_notes": "Checking UPI"},
        )
        assert v_rev.status_code == 200
        assert client.get("/api/upload/E2E-001").json()["status"] == "needs_review"
        blocked2 = client.post(
            "/api/notices/",
            json={
                "notice_id": "N-001",
                "target_id": "E2E-001",
                "recipient": "abuse@example.invalid",
                "evidence_hash": "abc123",
            },
        )
        assert blocked2.status_code == 409

        # 6. Officer approves as verified_fraud -> draft notice succeeds
        v_ok = client.post(
            "/api/verify/",
            json={"target_id": "E2E-001", "status": "verified_fraud", "analyst_notes": "Confirmed match"},
        )
        assert v_ok.status_code == 200
        assert client.get("/api/upload/E2E-001").json()["status"] == "verified_fraud"
        assert len(client.get("/api/verify/").json()["verifications"]) == 1

        created = client.post(
            "/api/notices/",
            json={
                "notice_id": "../../escape_attempt",
                "target_id": "E2E-001",
                "recipient": "abuse@example.invalid",
                "evidence_hash": "abc123",
            },
        )
        assert created.status_code == 200
        out_path = Path(created.json()["file_path"]).resolve()
        assert out_path.parent == (evidence_dir / "notices").resolve()
        assert out_path.exists()
        assert "DRAFT" in out_path.read_text(encoding="utf-8")

        # 7. Validation checks & config status
        assert client.post("/api/upload/", json={"id": "   ", "narrative": "x"}).status_code == 400
        assert client.post("/api/upload/", json={"id": "BAD-AMT", "narrative": "x", "amount_inr": -1}).status_code == 400
        assert client.post("/api/verify/", json={"target_id": " ", "status": "pending"}).status_code == 400
        assert client.get("/api/config/scoring").status_code == 200
        status_data = client.get("/api/config/status").json()
        assert status_data["classifier_mode"] == "keyword_rule_based"
        assert status_data["llm_integration_active"] is False
        assert status_data["auto_dispatch_enabled"] is False


def test_evidence_manifest_verification_detects_tampering(tmp_path):
    artifact = tmp_path / "sample.html"
    artifact.write_text("<h1>Original</h1>", encoding="utf-8")
    manifest_path = create_evidence_manifest(
        "target-1",
        [{"type": "dom_html", "path": str(artifact), "sha256": sha256_bytes(artifact.read_bytes())}],
        tmp_path,
    )

    ok_res = verify_evidence_manifest(manifest_path)
    assert ok_res["valid"] is True
    assert ok_res["manifest_valid"] is True

    # Tamper with artifact content
    artifact.write_text("<h1>Tampered</h1>", encoding="utf-8")
    bad_art = verify_evidence_manifest(manifest_path)
    assert bad_art["valid"] is False
    assert bad_art["manifest_valid"] is True
    assert bad_art["artifacts"][0]["valid"] is False

    # Restore artifact and tamper with manifest metadata
    artifact.write_text("<h1>Original</h1>", encoding="utf-8")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["target_id"] = "tampered-target"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")
    bad_manifest = verify_evidence_manifest(manifest_path)
    assert bad_manifest["valid"] is False
    assert bad_manifest["manifest_valid"] is False


def test_ssrf_and_scheme_protection(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")

    for bad_url in (
        "http://127.0.0.1:8000/health",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "file:///etc/passwd",
    ):
        allowed, code = validate_public_http_url(bad_url, resolve_dns=False)
        assert allowed is False
        assert code in {"SSRF_BLOCKED", "BLOCKED_SCHEME"}

    obs_res = asyncio.run(fetch_first_pass("http://127.0.0.1:8000/health"))
    assert obs_res["error_code"] == "SSRF_BLOCKED"

    rw_res = asyncio.run(capture_chromium("file:///etc/passwd"))
    assert rw_res["error_code"] == "BLOCKED_SCHEME"


def test_rescan_all_targets_isolates_per_target_errors(tmp_path, monkeypatch):
    _setup_isolated_env(tmp_path, monkeypatch)
    conn = db.get_connection()
    try:
        with conn:
            conn.executemany(
                "INSERT INTO monitored_targets (target_id, url) VALUES (?, ?)",
                [
                    ("fail.invalid", "https://fail.invalid"),
                    ("ok.invalid", "https://ok.invalid"),
                ],
            )
    finally:
        conn.close()

    async def fake_scan(target_id: str, url: str):
        if target_id == "fail.invalid":
            raise RuntimeError("simulated scan crash")
        return {"target_id": target_id, "url": url, "status_code": 200, "alerts_emitted": []}

    monkeypatch.setattr(monitor, "scan_target", fake_scan)
    results = asyncio.run(monitor.rescan_all_targets())
    assert len(results) == 2
    by_id = {r["target_id"]: r for r in results}
    assert by_id["fail.invalid"]["error_code"] == "SCAN_ERROR"
    assert by_id["ok.invalid"]["status_code"] == 200


def test_chromium_route_interception_blocks_ssrf_redirects_iframes_and_schemes(monkeypatch, caplog):
    from backend.core.browsers import common, rustwright

    class _FakeRequest:
        def __init__(self, url, resource_type="document", method="GET", is_nav=True, redirected_from=None):
            self.url = url
            self.resource_type = resource_type
            self.method = method
            self._is_nav = is_nav
            self.redirected_from = redirected_from

        def is_navigation_request(self):
            return self._is_nav

    class _FakeRoute:
        def __init__(self, req):
            self.request = req
            self.aborted_reason = None
            self.continued = False

        async def abort(self, reason=None):
            self.aborted_reason = reason

        async def continue_(self):
            self.continued = True

    def _fake_getaddrinfo(host, port, type=0):
        if host == "public.example.com":
            return [(2, 1, 6, "", ("93.184.216.34", 0))]
        if host == "rebind-iframe.example":
            return [(2, 1, 6, "", ("10.1.2.3", 0))]
        raise OSError("unknown host")

    monkeypatch.setattr(common.socket, "getaddrinfo", _fake_getaddrinfo)
    blocked = []

    with caplog.at_level("WARNING"):
        # 1. Redirect to localhost
        r_localhost = _FakeRoute(_FakeRequest("http://localhost/admin", redirected_from=object()))
        asyncio.run(rustwright.handle_browser_route(r_localhost, blocked))
        assert r_localhost.aborted_reason == "blockedbyclient" and not r_localhost.continued
        assert blocked[-1]["reason_code"] == "SSRF_BLOCKED" and blocked[-1]["is_redirect"] is True

        # 2. Redirect to 127.0.0.1
        r_loopback = _FakeRoute(_FakeRequest("http://127.0.0.1:8000/health", redirected_from=object()))
        asyncio.run(rustwright.handle_browser_route(r_loopback, blocked))
        assert r_loopback.aborted_reason == "blockedbyclient"
        assert blocked[-1]["reason_code"] == "SSRF_BLOCKED" and blocked[-1]["is_redirect"] is True

        # 3. Redirect to 169.254.169.254 (cloud metadata)
        r_meta = _FakeRoute(_FakeRequest("http://169.254.169.254/latest/meta-data/", redirected_from=object()))
        asyncio.run(rustwright.handle_browser_route(r_meta, blocked))
        assert r_meta.aborted_reason == "blockedbyclient"
        assert blocked[-1]["reason_code"] == "SSRF_BLOCKED" and blocked[-1]["is_redirect"] is True

        # 4. IPv4-mapped IPv6 private address
        for mapped_url in ("http://[::ffff:127.0.0.1]/secret", "http://[::ffff:169.254.169.254]/meta"):
            r_mapped = _FakeRoute(_FakeRequest(mapped_url))
            asyncio.run(rustwright.handle_browser_route(r_mapped, blocked))
            assert r_mapped.aborted_reason == "blockedbyclient"
            assert blocked[-1]["reason_code"] == "SSRF_BLOCKED"

        # 5. JavaScript navigation to internal IP
        r_js_nav = _FakeRoute(_FakeRequest("http://10.0.0.5/internal", resource_type="document", is_nav=True))
        asyncio.run(rustwright.handle_browser_route(r_js_nav, blocked))
        assert r_js_nav.aborted_reason == "blockedbyclient"
        assert blocked[-1]["is_navigation"] is True and blocked[-1]["reason_code"] == "SSRF_BLOCKED"

        # 6. Iframe targeting internal host via DNS resolution
        r_iframe = _FakeRoute(_FakeRequest("https://rebind-iframe.example/frame", resource_type="document", is_nav=True))
        asyncio.run(rustwright.handle_browser_route(r_iframe, blocked))
        assert r_iframe.aborted_reason == "blockedbyclient"
        assert blocked[-1]["reason_code"] == "SSRF_BLOCKED"

        # 7. Legitimate public website navigation continues
        r_public = _FakeRoute(_FakeRequest("https://public.example.com/page"))
        asyncio.run(rustwright.handle_browser_route(r_public, blocked))
        assert r_public.continued is True and r_public.aborted_reason is None

        # 8. Unsafe URL schemes blocked
        for unsafe in (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "chrome://settings",
            "ftp://public.example.com/file.bin",
            "data:text/html,<script>alert(1)</script>",
            "blob:https://public.example.com/uuid",
        ):
            r_unsafe = _FakeRoute(_FakeRequest(unsafe))
            asyncio.run(rustwright.handle_browser_route(r_unsafe, blocked))
            assert r_unsafe.aborted_reason == "blockedbyclient"
            assert blocked[-1]["reason_code"] == "BLOCKED_SCHEME"

    assert len(blocked) == 13
    assert any("Blocked Chromium request" in rec.message for rec in caplog.records)
