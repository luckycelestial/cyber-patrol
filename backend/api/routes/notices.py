from fastapi import APIRouter, HTTPException

from backend.core.browsers.common import get_evidence_dir
from backend.core.db import get_connection
from backend.core.notice_gen import generate_section_79_notice
from contracts.schemas import Notice, VerificationStatus

router = APIRouter()


@router.post("/")
def create_notice(notice: Notice):
    if not notice.notice_id.strip() or not notice.target_id.strip() or not notice.recipient.strip():
        raise HTTPException(status_code=400, detail="notice_id, target_id, and recipient are required.")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT status FROM verifications WHERE target_id = ?",
            (notice.target_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None or row["status"] != VerificationStatus.VERIFIED_FRAUD.value:
        current = row["status"] if row is not None else "pending"
        raise HTTPException(
            status_code=409,
            detail=(
                f"Draft notice blocked: target '{notice.target_id}' has status '{current}'. "
                "Officer approval ('verified_fraud') is required before generating a draft notice."
            ),
        )

    notices_dir = get_evidence_dir() / "notices"
    try:
        out = generate_section_79_notice(notice, notices_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "notice_id": notice.notice_id,
        "target_id": notice.target_id,
        "status": "draft",
        "file_path": str(out),
        "disclaimer": "Draft generated locally for officer review only; not automatically dispatched.",
    }
