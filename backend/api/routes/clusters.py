from collections import defaultdict
from typing import Any, Dict, List

from fastapi import APIRouter

from backend.core.clustering import build_infrastructure_clusters
from backend.core.db import get_connection

router = APIRouter()


@router.get("/")
def get_clusters():
    conn = get_connection()
    try:
        comp_rows = conn.execute(
            """
            SELECT
                c.id,
                c.source,
                c.reported_at,
                COALESCE(r.fraud_type, 'unknown') AS fraud_type,
                COALESCE(r.overall_risk, 0.0) AS overall_risk,
                COALESCE(v.status, r.status, 'pending') AS status
            FROM complaints c
            LEFT JOIN risk_assessments r ON r.complaint_id = c.id
            LEFT JOIN verifications v ON v.target_id = c.id
            ORDER BY c.reported_at DESC
            """
        ).fetchall()

        ind_rows = conn.execute(
            """
            SELECT complaint_id, indicator_type, indicator_value
            FROM complaint_indicators
            """
        ).fetchall()
    finally:
        conn.close()

    inds_by_complaint: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in ind_rows:
        inds_by_complaint[row["complaint_id"]].append({
            "type": row["indicator_type"],
            "value": row["indicator_value"],
        })

    targets: List[Dict[str, Any]] = [
        {
            "id": row["id"],
            "label": row["id"],
            "fraud_type": row["fraud_type"],
            "overall_risk": row["overall_risk"],
            "status": row["status"],
            "indicators": inds_by_complaint.get(row["id"], []),
        }
        for row in comp_rows
    ]
    return build_infrastructure_clusters(targets)
