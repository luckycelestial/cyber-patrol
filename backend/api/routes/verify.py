from datetime import datetime, timezone
from fastapi import APIRouter
from pydantic import BaseModel
from contracts.schemas import VerificationStatus
from backend.core.db import get_connection

router = APIRouter()


class VerifyRequest(BaseModel):
    target_id: str
    status: VerificationStatus
    analyst_notes: str = ""


@router.post("/")
def update_verification(payload: VerifyRequest):
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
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
    return {"target_id": payload.target_id, "status": payload.status.value, "updated_at": now}
