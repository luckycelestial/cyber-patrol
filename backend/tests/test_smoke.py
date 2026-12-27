from datetime import datetime, timezone
import json

from backend.ai.extractor import extract_indicators
from backend.api.routes.upload import ingest_complaint
from backend.core import db
from backend.core.graph import run_triage_pipeline
from backend.core.scorer import compute_risk_score
from contracts.schemas import Complaint, Indicator, IndicatorType


def test_extract_indicators_smoke():
    inds = extract_indicators("Pay at https://example.in or scam@okaxis or +919876543210")
    types = {i.type.value for i in inds}
    assert "url" in types
    assert "upi_id" in types
    assert "phone" in types


def test_risk_scorer_smoke():
    score = compute_risk_score(["blacklist_hit", "cloaking_detected"])
    assert score["overall_risk"] == 55.0


def _setup_temp_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_patrol.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db()
    return test_db


def test_pipeline_persists_complaint_indicators_and_risk_without_blacklist_hit(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    reported_at = datetime(2026, 1, 15, 10, 30, 0, tzinfo=timezone.utc)
    complaint = Complaint(
        id="CMP-001",
        source="ncrp",
        narrative="Urgent KYC update at https://clean.example.in or pay help@okaxis",
        reported_at=reported_at,
        amount_inr=2500.5,
        indicators=[
            Indicator(
                type=IndicatorType.UPI_ID,
                value="HELP@OKAXIS",
                confidence=0.85,
                source="caller",
                metadata={"note": "caller-supplied"},
            ),
            Indicator(
                type=IndicatorType.DOMAIN,
                value="clean.example.in",
                confidence=0.9,
                source="caller",
                metadata={"channel": "sms"},
            ),
        ],
    )

    result = run_triage_pipeline(complaint)

    assert result["complaint_id"] == "CMP-001"
    assert result["red_flags"] == []
    assert result["status"] == "pending"
    assert result["risk"] == {"overall_risk": 0.0, "payment_risk": 0.0}
    assert result["classification"]["fraud_type"] == "kyc_phishing"
    assert len(result["indicators"]) == 3

    conn = db.get_connection()
    try:
        comp_row = conn.execute(
            "SELECT id, source, narrative, reported_at, amount_inr FROM complaints WHERE id = ?",
            ("CMP-001",),
        ).fetchone()
        assert comp_row is not None
        assert comp_row["source"] == "ncrp"
        assert comp_row["narrative"] == complaint.narrative
        assert comp_row["reported_at"] == reported_at.isoformat()
        assert comp_row["amount_inr"] == 2500.5

        ind_rows = conn.execute(
            """
            SELECT indicator_type, indicator_value, confidence, source, metadata_json
            FROM complaint_indicators
            WHERE complaint_id = ?
            ORDER BY indicator_type, indicator_value
            """,
            ("CMP-001",),
        ).fetchall()
        assert len(ind_rows) == 3
        by_type = {row["indicator_type"]: row for row in ind_rows}
        assert by_type["upi_id"]["indicator_value"] == "HELP@OKAXIS"
        assert by_type["upi_id"]["confidence"] == 0.85
        assert by_type["upi_id"]["source"] == "caller"
        assert json.loads(by_type["upi_id"]["metadata_json"]) == {"note": "caller-supplied"}
        assert by_type["domain"]["indicator_value"] == "clean.example.in"
        assert by_type["url"]["indicator_value"] == "https://clean.example.in"

        risk_row = conn.execute(
            """
            SELECT overall_risk, payment_risk, fraud_type, explanation, red_flags_json, status, assessed_at
            FROM risk_assessments
            WHERE complaint_id = ?
            """,
            ("CMP-001",),
        ).fetchone()
        assert risk_row is not None
        assert risk_row["overall_risk"] == 0.0
        assert risk_row["payment_risk"] == 0.0
        assert risk_row["fraud_type"] == "kyc_phishing"
        assert risk_row["explanation"] == result["classification"]["explanation"]
        assert json.loads(risk_row["red_flags_json"]) == []
        assert risk_row["status"] == "pending"
        assert risk_row["assessed_at"]
    finally:
        conn.close()


def test_pipeline_exact_blacklist_match_sets_blacklist_hit(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    conn = db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                ("upi_id", "fraud@okaxis"),
            )
    finally:
        conn.close()

    non_matching = Complaint(
        id="CMP-002",
        narrative="Transfer to innocent@okaxis for verification",
    )
    res_no_match = run_triage_pipeline(non_matching)
    assert res_no_match["red_flags"] == []
    assert res_no_match["risk"]["overall_risk"] == 0.0

    matching = Complaint(
        id="CMP-003",
        narrative="Transfer to fraud@okaxis for verification",
    )
    res_match = ingest_complaint(matching)
    assert res_match["red_flags"] == ["blacklist_hit"]
    assert res_match["risk"]["overall_risk"] == 35.0
    assert res_match["risk"]["payment_risk"] == 21.0
    assert res_match["status"] == "pending"


def test_pipeline_repeat_submission_replaces_indicators_without_duplicates(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    conn = db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                ("upi_id", "bad@okaxis"),
            )
    finally:
        conn.close()

    first = Complaint(
        id="CMP-REPEAT",
        source="manual",
        narrative="First report mentioning old@okaxis and https://old.example.in",
        amount_inr=1000.0,
    )
    first_result = run_triage_pipeline(first)
    assert first_result["red_flags"] == []
    assert first_result["risk"]["overall_risk"] == 0.0

    second = Complaint(
        id="CMP-REPEAT",
        source="ncrp",
        narrative="Updated loan report mentioning bad@okaxis and bad@okaxis",
        amount_inr=5000.0,
        indicators=[
            Indicator(
                type=IndicatorType.UPI_ID,
                value="bad@okaxis",
                confidence=0.95,
                source="analyst",
                metadata={"verified": False},
            )
        ],
    )
    second_result = run_triage_pipeline(second)
    assert second_result["red_flags"] == ["blacklist_hit"]
    assert second_result["risk"]["overall_risk"] == 35.0
    assert isinstance(second_result["classification"]["fraud_type"], str)
    assert len(second_result["classification"]["fraud_type"]) > 0
    assert len(second_result["indicators"]) == 1

    conn = db.get_connection()
    try:
        comp_row = conn.execute(
            "SELECT source, narrative, amount_inr FROM complaints WHERE id = ?",
            ("CMP-REPEAT",),
        ).fetchone()
        assert comp_row["source"] == "ncrp"
        assert comp_row["narrative"] == second.narrative
        assert comp_row["amount_inr"] == 5000.0

        ind_rows = conn.execute(
            """
            SELECT indicator_type, indicator_value, confidence, source, metadata_json
            FROM complaint_indicators
            WHERE complaint_id = ?
            """,
            ("CMP-REPEAT",),
        ).fetchall()
        assert len(ind_rows) == 1
        assert ind_rows[0]["indicator_type"] == "upi_id"
        assert ind_rows[0]["indicator_value"] == "bad@okaxis"
        assert ind_rows[0]["confidence"] == 0.95
        assert ind_rows[0]["source"] == "analyst"
        assert json.loads(ind_rows[0]["metadata_json"]) == {"verified": False}

        risk_rows = conn.execute(
            "SELECT overall_risk, fraud_type, red_flags_json, status FROM risk_assessments WHERE complaint_id = ?",
            ("CMP-REPEAT",),
        ).fetchall()
        assert len(risk_rows) == 1
        assert risk_rows[0]["overall_risk"] == 35.0
        assert risk_rows[0]["fraud_type"] == second_result["classification"]["fraud_type"]
        assert json.loads(risk_rows[0]["red_flags_json"]) == ["blacklist_hit"]
        assert risk_rows[0]["status"] == "pending"
    finally:
        conn.close()
