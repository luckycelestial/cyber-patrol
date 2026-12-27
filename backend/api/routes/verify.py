from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from contracts.schemas import VerificationStatus
from backend.core.db import get_connection

router = APIRouter()


class VerifyRequest(BaseModel):
    target_id: str
    status: VerificationStatus
    analyst_notes: str = ""


@router.get("/")
def list_verifications():
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT target_id, status, analyst_notes, updated_at
            FROM verifications
            ORDER BY updated_at DESC
            """
        ).fetchall()
    finally:
        conn.close()
    return {"verifications": [dict(r) for r in rows]}


@router.post("/")
def update_verification(payload: VerifyRequest):
    if not payload.target_id.strip():
        raise HTTPException(status_code=400, detail="target_id must not be empty.")
    now = datetime.now(timezone.utc).isoformat()
    conn = get_connection()
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO verifications (target_id, status, analyst_notes, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(target_id) DO UPDATE SET
                  status=excluded.status,
                  analyst_notes=excluded.analyst_notes,
                  updated_at=excluded.updated_at
                """,
                (payload.target_id, payload.status.value, payload.analyst_notes, now),
            )
            conn.execute(
                """
                UPDATE risk_assessments
                SET status = ?
                WHERE complaint_id = ?
                """,
                (payload.status.value, payload.target_id),
            )
    finally:
        conn.close()
    return {
        "target_id": payload.target_id,
        "status": payload.status.value,
        "analyst_notes": payload.analyst_notes,
        "updated_at": now,
    }
