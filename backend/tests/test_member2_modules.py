"""Mocked tests for Member 2 domain intelligence, cloaking diff, scorer explanations, and LangGraph enrichment."""

import json

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.core import db, domain_intel, graph
from backend.core.cloaking import diff_user_agents
from backend.core.scorer import explain_risk_score
from contracts.schemas import Complaint


def _setup_temp_db(tmp_path, monkeypatch):
    test_db = tmp_path / "member2_test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setenv("DB_PATH", str(test_db))
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")
    db.init_db()
    return test_db


def test_domain_intel_valid_domain_mocked(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")
    monkeypatch.setattr(domain_intel, "_resolve_public_dns_ips", lambda d, t: (["93.184.216.34"], ["2606:2800:220:1:248:1893:25c8:1946"], None))
    monkeypatch.setattr(
        domain_intel,
        "_fetch_dns_doh_records",
        lambda d, rtype, t: (["10 mail.example.com."] if rtype == "MX" else ["ns1.example.com."], ""),
    )
    monkeypatch.setattr(
        domain_intel,
        "_fetch_rdap_whois",
        lambda d, t: (
            {
                "registered_at": "2020-01-01T00:00:00Z",
                "expires_at": "2030-01-01T00:00:00Z",
                "whois_age_days": 2000,
                "registrar": "Example Registrar",
                "provider": "https://rdap.org/domain",
            },
            None,
        ),
    )
    monkeypatch.setattr(
        domain_intel,
        "_fetch_ip_asn_intel",
        lambda ip, t: ({"ip": ip, "asn": "AS15133", "org": "AS15133 Edgecast", "country": "US"}, None),
    )
    monkeypatch.setattr(
        domain_intel,
        "_inspect_ssl_certificate",
        lambda d, ip, t: (
            {
                "issuer": "DigiCert Inc",
                "subject": d,
                "not_before": "Jan 1 00:00:00 2026 GMT",
                "not_after": "Dec 31 23:59:59 2027 GMT",
                "hostname_verified": True,
                "is_expired": False,
            },
            None,
        ),
    )

    info = domain_intel.enrich_domain("https://Example.COM/login")
    assert info["domain"] == "example.com"
    assert info["status"] == "ok"
    assert info["errors"] == []
    assert info["dns_a"] == ["93.184.216.34"]
    assert info["dns_aaaa"] == ["2606:2800:220:1:248:1893:25c8:1946"]
    assert info["dns_mx"] == ["10 mail.example.com."]
    assert info["dns_ns"] == ["ns1.example.com."]
    assert info["whois_age_days"] == 2000
    assert info["asn"] == "AS15133"
    assert info["ssl_issuer"] == "DigiCert Inc"
    assert info["ssl"]["hostname_verified"] is True
    assert info["checked_at"]
    assert info["provenance"]["dns_a_aaaa"] == "system_resolver"
    assert info["provenance"]["ssl"] == "direct_tls_pinned_ip"


def test_domain_intel_invalid_and_ssrf_blocked(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")

    for invalid in ("", "not_a_domain", "bad..example.com"):
        res = domain_intel.enrich_domain(invalid)
        assert res["status"] == "invalid"
        assert "INVALID_DOMAIN" in res["errors"]

    for blocked in (
        "localhost",
        "sub.localhost",
        "127.0.0.1",
        "10.20.30.40",
        "169.254.169.254",
        "metadata.google.internal",
        "file:///etc/passwd",
    ):
        res = domain_intel.enrich_domain(blocked)
        assert res["status"] == "blocked"
        assert res["errors"][0] in {"SSRF_BLOCKED", "BLOCKED_SCHEME"}

    # DNS resolution returning private IP must be blocked before RDAP/SSL/IP calls
    monkeypatch.setattr(domain_intel.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("192.168.1.50", 0))])
    called_outbound = []
    monkeypatch.setattr(domain_intel, "_fetch_rdap_whois", lambda *a: called_outbound.append("rdap") or ({}, None))
    monkeypatch.setattr(domain_intel, "_inspect_ssl_certificate", lambda *a: called_outbound.append("ssl") or ({}, None))

    rebind_res = domain_intel.enrich_domain("rebind-test.example")
    assert rebind_res["status"] == "blocked"
    assert "SSRF_BLOCKED" in rebind_res["errors"]
    assert called_outbound == []


def test_domain_intel_timeouts_and_partial_failures(monkeypatch):
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")
    monkeypatch.setattr(domain_intel, "_resolve_public_dns_ips", lambda d, t: (["93.184.216.34"], [], None))
    monkeypatch.setattr(domain_intel, "_fetch_dns_doh_records", lambda d, rtype, t: ([], f"TIMEOUT ({rtype})"))
    monkeypatch.setattr(domain_intel, "_fetch_rdap_whois", lambda d, t: ({}, "WHOIS_TIMEOUT"))
    monkeypatch.setattr(domain_intel, "_fetch_ip_asn_intel", lambda ip, t: ({"asn": "AS15133"}, None))
    monkeypatch.setattr(
        domain_intel,
        "_inspect_ssl_certificate",
        lambda d, ip, t: ({"hostname_verified": False}, "SSL_VERIFICATION_FAILED"),
    )

    res = domain_intel.enrich_domain("partial-fail.example")
    assert res["status"] == "partial"
    assert res["asn"] == "AS15133"
    assert "WHOIS_TIMEOUT" in res["errors"]
    assert "TIMEOUT (MX)" in res["errors"]
    assert "SSL_VERIFICATION_FAILED" in res["errors"]

    # Offline replay mode skips live calls
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")
    offline = domain_intel.enrich_domain("offline-check.example")
    assert offline["status"] == "skipped_offline"
    assert offline["provenance"]["mode"] == "offline_replay"


def test_cloaking_detection_normalized_structural_diff():
    desktop_clean = "<html><head><title>Portal</title></head><body><h1>Welcome</h1>  <p>Safe text</p></body></html>"
    mobile_whitespace = "<html><head><title>portal</title></head><body><h1>Welcome</h1><p>Safe text</p></body></html>"
    same = diff_user_agents(desktop_clean, mobile_whitespace)
    assert same["cloaking_detected"] is False
    assert same["text_similarity"] == 1.0

    desktop_blog = "<html><head><title>Lifestyle Blog</title></head><body><p>Healthy cooking tips daily.</p></body></html>"
    mobile_phish = (
        "<html><head><title>Bank KYC Verify</title></head>"
        "<body><form action='https://evil.invalid/collect'>"
        "<input type='password' name='pin'/><p>Pay scam@okaxis now</p></form>"
        "<script src='https://evil.invalid/steal.js'></script>"
        "<a href='upi://pay?pa=scam@okaxis'>Pay</a></body></html>"
    )
    diff = diff_user_agents(
        desktop_blog,
        mobile_phish,
        desktop_status=200,
        mobile_status=200,
        desktop_final_url="https://blog.invalid/",
        mobile_final_url="https://phish.invalid/kyc",
    )
    assert diff["cloaking_detected"] is True
    assert diff["differences"]["title_mismatch"]["mobile"] == "Bank KYC Verify"
    assert diff["differences"]["form_delta"]["mobile_count"] == 1
    assert diff["differences"]["password_input_delta"]["mobile"] == 1
    assert diff["differences"]["mobile_only_upis"] == ["scam@okaxis"]
    assert diff["differences"]["redirect_mismatch"]["cross_domain"] is True
    assert any("script" in r.lower() for r in diff["reasons"])


def test_scorer_explain_risk_score_deduplicates_and_tiers():
    explained = explain_risk_score(["blacklist_hit", "blacklist_hit", "newly_registered_domain", "unknown_flag"])
    assert explained["overall_risk"] == 50.0
    assert explained["payment_risk"] == 30.0
    assert explained["risk_tier"] == "low"
    assert explained["contributions"] == {"blacklist_hit": 35.0, "newly_registered_domain": 15.0}
    assert explained["unknown_flags"] == ["unknown_flag"]
    assert "does not prove fraud" in explained["disclaimer"]


def test_langgraph_domain_enrichment_node_persists_and_scores_evidence(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    assert "domain_enrichment" in graph.investigation_graph.get_graph().nodes

    monkeypatch.setattr(
        graph,
        "enrich_domain",
        lambda d: {
            "domain": d,
            "status": "partial",
            "whois_age_days": 5,
            "dns_a": ["93.184.216.34"],
            "dns_aaaa": [],
            "dns_mx": [],
            "dns_ns": ["ns1.example.com"],
            "asn": "AS15133",
            "ssl_issuer": None,
            "ssl": {"hostname_verified": False},
            "errors": ["SSL_VERIFICATION_FAILED"],
            "provenance": {"whois": "mock_rdap"},
            "checked_at": "2026-12-27T14:00:00+00:00",
        },
    )

    complaint = Complaint(
        id="LG-DOM-001",
        source="ncrp",
        narrative="KYC alert at https://fresh-phish.example/login",
    )
    final_state = graph.investigation_graph.invoke({
        "complaint": complaint,
        "errors": [],
        "execution_metadata": {"orchestrator": "langgraph_state_graph", "nodes_executed": []},
    })

    assert "domain_enrichment" in final_state["execution_metadata"]["nodes_executed"]
    assert final_state["investigation_status"] == "completed"
    assert "newly_registered_domain" in final_state["red_flags"]
    assert "ssl_mismatch" in final_state["red_flags"]
    assert final_state["result"]["risk"]["overall_risk"] == 25.0  # 15 + 10
    assert final_state["result"]["status"] == "pending"

    with TestClient(app) as client:
        detail = client.get("/api/upload/LG-DOM-001")
        assert detail.status_code == 200
        body = detail.json()
        assert len(body["domain_intel"]) == 1
        assert body["domain_intel"][0]["domain"] == "fresh-phish.example"
        assert body["domain_intel"][0]["whois_age_days"] == 5
        assert body["domain_intel"][0]["asn"] == "AS15133"
        assert client.get("/api/config/status").json()["domain_enrichment_active"] is True
