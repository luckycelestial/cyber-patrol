"""Tests verifying real LangGraph StateGraph orchestration and FastAPI integration."""

import json

import pytest
from fastapi.testclient import TestClient
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph

from backend.api.main import app
from backend.core import db, graph
from contracts.schemas import Complaint, Indicator, IndicatorType


def _setup_temp_db(tmp_path, monkeypatch):
    test_db = tmp_path / "langgraph_test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setenv("DB_PATH", str(test_db))
    db.init_db()
    return test_db


def test_langgraph_state_graph_compiles_with_expected_nodes():
    raw_graph = graph.build_investigation_graph()
    assert isinstance(raw_graph, StateGraph)
    assert isinstance(graph.investigation_graph, CompiledStateGraph)

    node_names = set(graph.investigation_graph.get_graph().nodes.keys())
    for expected in graph.EXPECTED_NODE_NAMES:
        assert expected in node_names, f"Missing node: {expected}"
    assert "__start__" in node_names
    assert "__end__" in node_names


def test_graph_executes_ordinary_complaint_and_flows_state_end_to_end(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    conn = db.get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO blacklist (indicator_type, indicator_value) VALUES (?, ?)",
                ("upi_id", "scam-lg@okaxis"),
            )
    finally:
        conn.close()

    complaint = Complaint(
        id="LG-001",
        source="ncrp",
        narrative="Urgent KYC alert: pay scam-lg@okaxis",
        amount_inr=12000.0,
    )
    final_state = graph.investigation_graph.invoke({
        "complaint": complaint,
        "errors": [],
        "execution_metadata": {"orchestrator": "langgraph_state_graph", "nodes_executed": []},
    })

    assert final_state["execution_metadata"]["nodes_executed"] == list(graph.EXPECTED_NODE_NAMES)
    assert final_state["investigation_status"] == "completed"
    assert final_state["officer_review_status"] == "pending"
    assert final_state["blacklist_matches"] == [
        {"indicator_type": "upi_id", "indicator_value": "scam-lg@okaxis"}
    ]
    assert final_state["red_flags"] == ["blacklist_hit"]
    assert final_state["risk_assessment"]["overall_risk"] == 35.0
    assert final_state["risk_assessment"]["payment_risk"] == 21.0
    assert final_state["execution_metadata"]["persisted"] is True

    result = final_state["result"]
    assert set(result.keys()) == {
        "complaint_id",
        "indicators",
        "classification",
        "risk",
        "red_flags",
        "status",
    }
    assert result["status"] == "pending"

    conn = db.get_connection()
    try:
        assert conn.execute("SELECT id FROM complaints WHERE id = ?", ("LG-001",)).fetchone() is not None
        assert conn.execute(
            "SELECT COUNT(*) FROM complaint_indicators WHERE complaint_id = ?", ("LG-001",)
        ).fetchone()[0] == 1
        risk_row = conn.execute(
            "SELECT overall_risk, payment_risk, red_flags_json, status FROM risk_assessments WHERE complaint_id = ?",
            ("LG-001",),
        ).fetchone()
        assert risk_row["overall_risk"] == 35.0
        assert risk_row["payment_risk"] == 21.0
        assert json.loads(risk_row["red_flags_json"]) == ["blacklist_hit"]
        assert risk_row["status"] == "pending"
    finally:
        conn.close()


def test_graph_skips_blacklist_node_when_no_indicators_found(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    complaint = Complaint(
        id="LG-NO-IND",
        source="manual",
        narrative="Suspicious phone call without any URL, UPI, or phone number listed.",
    )
    final_state = graph.investigation_graph.invoke({
        "complaint": complaint,
        "errors": [],
        "execution_metadata": {"orchestrator": "langgraph_state_graph", "nodes_executed": []},
    })

    executed = final_state["execution_metadata"]["nodes_executed"]
    assert "blacklist_correlation" not in executed
    assert executed == [
        "validate_complaint",
        "extract_indicators",
        "classify_fraud",
        "assess_risk",
        "persist_investigation",
        "finalize_investigation",
    ]
    assert final_state["result"]["risk"] == {"overall_risk": 0.0, "payment_risk": 0.0}
    assert final_state["result"]["red_flags"] == []
    assert final_state["result"]["status"] == "pending"


def test_graph_routes_invalid_complaint_to_failure_path(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    bad = Complaint(id="   ", narrative="Empty ID complaint", amount_inr=100.0)
    final_state = graph.investigation_graph.invoke({
        "complaint": bad,
        "errors": [],
        "execution_metadata": {"orchestrator": "langgraph_state_graph", "nodes_executed": []},
    })

    assert final_state["execution_metadata"]["nodes_executed"] == [
        "validate_complaint",
        "finalize_investigation",
    ]
    assert final_state["investigation_status"] == "failed"
    assert final_state["officer_review_status"] == "pending"
    assert final_state["complaint"] == bad
    assert final_state["result"]["status"] == "failed"
    assert len(final_state["errors"]) >= 1

    with pytest.raises(graph.PipelineExecutionError) as exc_info:
        graph.run_triage_pipeline(bad)
    assert exc_info.value.http_status == 400


def test_graph_handles_node_failures_without_silent_success(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    complaint = Complaint(id="LG-FAIL", narrative="KYC message with fail@okaxis")

    # 1. Extraction failure
    def boom_extract(_text):
        raise RuntimeError("extractor boom")

    monkeypatch.setattr(graph, "extract_indicators", boom_extract)
    with pytest.raises(graph.PipelineExecutionError) as exc_info:
        graph.run_triage_pipeline(complaint)
    assert "extractor boom" in str(exc_info.value)
    assert exc_info.value.http_status == 500
    assert exc_info.value.state["complaint"] == complaint
    assert "persist_investigation" not in exc_info.value.state["execution_metadata"]["nodes_executed"]


def test_graph_handles_classifier_and_db_failures(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    complaint = Complaint(id="LG-CLS-FAIL", narrative="Loan app with test@okaxis")

    def boom_classify(_narrative, _indicators):
        raise RuntimeError("classifier boom")

    monkeypatch.setattr(graph, "classify_fraud", boom_classify)
    with pytest.raises(graph.PipelineExecutionError) as exc_info:
        graph.run_triage_pipeline(complaint)
    assert "classifier boom" in str(exc_info.value)
    assert "persist_investigation" not in exc_info.value.state["execution_metadata"]["nodes_executed"]

    # Confirm nothing persisted on failed run
    conn = db.get_connection()
    try:
        assert conn.execute("SELECT COUNT(*) FROM complaints WHERE id = ?", ("LG-CLS-FAIL",)).fetchone()[0] == 0
    finally:
        conn.close()


def test_graph_repeat_submission_deduplicates_indicators(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    c_first = Complaint(
        id="LG-DUP",
        narrative="First report with old@okaxis and https://old.invalid",
    )
    graph.run_triage_pipeline(c_first)

    c_second = Complaint(
        id="LG-DUP",
        narrative="Updated report with same@okaxis and same@okaxis",
        indicators=[
            Indicator(
                type=IndicatorType.UPI_ID,
                value="SAME@OKAXIS",
                confidence=0.9,
                source="analyst",
                metadata={"checked": True},
            )
        ],
    )
    res = graph.run_triage_pipeline(c_second)
    assert len(res["indicators"]) == 1
    assert res["indicators"][0]["value"] == "SAME@OKAXIS"
    assert res["indicators"][0]["confidence"] == 0.9
    assert res["indicators"][0]["source"] == "analyst"

    conn = db.get_connection()
    try:
        rows = conn.execute(
            "SELECT indicator_type, indicator_value FROM complaint_indicators WHERE complaint_id = ?",
            ("LG-DUP",),
        ).fetchall()
        assert len(rows) == 1
    finally:
        conn.close()


def test_upload_endpoint_invokes_compiled_langgraph_and_config_reports_true(tmp_path, monkeypatch):
    _setup_temp_db(tmp_path, monkeypatch)
    invocations = []
    real_compiled = graph.investigation_graph

    class _SpyGraph:
        def invoke(self, state):
            invocations.append(state["complaint"].id)
            return real_compiled.invoke(state)

    monkeypatch.setattr(graph, "investigation_graph", _SpyGraph())

    with TestClient(app) as client:
        resp = client.post(
            "/api/upload/",
            json={"id": "LG-API-001", "source": "manual", "narrative": "KYC test https://safe.invalid"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["complaint_id"] == "LG-API-001"
        assert body["status"] == "pending"
        assert invocations == ["LG-API-001"]

        bad_resp = client.post("/api/upload/", json={"id": "  ", "narrative": "invalid"})
        assert bad_resp.status_code == 400
        assert invocations == ["LG-API-001", "  "]

        status = client.get("/api/config/status").json()
        assert status["langgraph_active"] is True
        assert status["orchestration_mode"] == "langgraph_state_graph"
