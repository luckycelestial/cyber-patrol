import json
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Query

from backend.core.db import get_connection
from backend.core.graph import PipelineExecutionError, investigation_graph, run_triage_pipeline
from contracts.schemas import Complaint

router = APIRouter()


@router.post("/")
def ingest_complaint(complaint: Complaint):
    # Validation, extraction, blacklist correlation, classification, scoring, and persistence
    # execute inside the compiled LangGraph `investigation_graph` via `run_triage_pipeline`.
    _ = investigation_graph
    try:
        return run_triage_pipeline(complaint)
    except PipelineExecutionError as exc:
        raise HTTPException(status_code=exc.http_status, detail="; ".join(exc.errors)) from exc


@router.get("/")
def list_investigations(limit: int = Query(default=50, ge=1, le=500)):
    """List persisted complaints with their latest risk assessments and verification status."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                c.id,
                c.source,
                c.narrative,
                c.reported_at,
                c.amount_inr,
                COALESCE(r.overall_risk, 0.0) AS overall_risk,
                COALESCE(r.payment_risk, 0.0) AS payment_risk,
                COALESCE(r.fraud_type, 'unassessed') AS fraud_type,
                COALESCE(r.explanation, '') AS explanation,
                COALESCE(r.red_flags_json, '[]') AS red_flags_json,
                COALESCE(v.status, r.status, 'pending') AS status,
                COALESCE(v.analyst_notes, '') AS analyst_notes,
                r.assessed_at,
                (SELECT COUNT(*) FROM complaint_indicators ci WHERE ci.complaint_id = c.id) AS indicator_count
            FROM complaints c
            LEFT JOIN risk_assessments r ON r.complaint_id = c.id
            LEFT JOIN verifications v ON v.target_id = c.id
            ORDER BY c.reported_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    items: List[Dict[str, Any]] = []
    for row in rows:
        items.append({
            "complaint_id": row["id"],
            "source": row["source"],
            "narrative": row["narrative"],
            "reported_at": row["reported_at"],
            "amount_inr": row["amount_inr"],
            "overall_risk": row["overall_risk"],
            "payment_risk": row["payment_risk"],
            "fraud_type": row["fraud_type"],
            "explanation": row["explanation"],
            "red_flags": json.loads(row["red_flags_json"]),
            "status": row["status"],
            "analyst_notes": row["analyst_notes"],
            "assessed_at": row["assessed_at"],
            "indicator_count": row["indicator_count"],
        })
    return {"investigations": items, "count": len(items)}


@router.get("/{complaint_id}")
def get_investigation(complaint_id: str):
    """Fetch a single complaint investigation with its indicators, risk assessment, and verification status."""
    conn = get_connection()
    try:
        comp = conn.execute(
            """
            SELECT
                c.id,
                c.source,
                c.narrative,
                c.reported_at,
                c.amount_inr,
                r.overall_risk,
                r.payment_risk,
                r.fraud_type,
                r.explanation,
                r.red_flags_json,
                r.status AS risk_status,
                r.assessed_at,
                v.status AS verification_status,
                v.analyst_notes,
                v.updated_at AS verified_at
            FROM complaints c
            LEFT JOIN risk_assessments r ON r.complaint_id = c.id
            LEFT JOIN verifications v ON v.target_id = c.id
            WHERE c.id = ?
            """,
            (complaint_id,),
        ).fetchone()
        if comp is None:
            raise HTTPException(status_code=404, detail=f"Complaint '{complaint_id}' not found.")

        ind_rows = conn.execute(
            """
            SELECT indicator_type, indicator_value, confidence, source, metadata_json
            FROM complaint_indicators
            WHERE complaint_id = ?
            ORDER BY id ASC
            """,
            (complaint_id,),
        ).fetchall()
        intel_rows = conn.execute(
            """
            SELECT
                domain, status, whois_age_days, dns_a_json, dns_aaaa_json,
                dns_mx_json, dns_ns_json, asn, ssl_issuer, ssl_json,
                errors_json, provenance_json, checked_at
            FROM domain_intel
            WHERE complaint_id = ?
            ORDER BY id ASC
            """,
            (complaint_id,),
        ).fetchall()
    finally:
        conn.close()

    indicators = [
        {
            "type": r["indicator_type"],
            "value": r["indicator_value"],
            "confidence": r["confidence"],
            "source": r["source"],
            "metadata": json.loads(r["metadata_json"]),
        }
        for r in ind_rows
    ]
    domain_intel = [
        {
            "domain": r["domain"],
            "status": r["status"],
            "whois_age_days": r["whois_age_days"],
            "dns_a": json.loads(r["dns_a_json"]),
            "dns_aaaa": json.loads(r["dns_aaaa_json"]),
            "dns_mx": json.loads(r["dns_mx_json"]),
            "dns_ns": json.loads(r["dns_ns_json"]),
            "asn": r["asn"],
            "ssl_issuer": r["ssl_issuer"],
            "ssl": json.loads(r["ssl_json"]),
            "errors": json.loads(r["errors_json"]),
            "provenance": json.loads(r["provenance_json"]),
            "checked_at": r["checked_at"],
        }
        for r in intel_rows
    ]
    return {
        "complaint_id": comp["id"],
        "source": comp["source"],
        "narrative": comp["narrative"],
        "reported_at": comp["reported_at"],
        "amount_inr": comp["amount_inr"],
        "indicators": indicators,
        "domain_intel": domain_intel,
        "classification": {
            "fraud_type": comp["fraud_type"] or "unassessed",
            "explanation": comp["explanation"] or "",
        },
        "risk": {
            "overall_risk": comp["overall_risk"] if comp["overall_risk"] is not None else 0.0,
            "payment_risk": comp["payment_risk"] if comp["payment_risk"] is not None else 0.0,
        },
        "red_flags": json.loads(comp["red_flags_json"]) if comp["red_flags_json"] else [],
        "status": comp["verification_status"] or comp["risk_status"] or "pending",
        "analyst_notes": comp["analyst_notes"] or "",
        "assessed_at": comp["assessed_at"],
        "verified_at": comp["verified_at"],
    }
