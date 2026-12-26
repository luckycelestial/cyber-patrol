from pathlib import Path
from fastapi import APIRouter
from contracts.schemas import Notice
from backend.core.notice_gen import generate_section_79_notice

router = APIRouter()


@router.post("/")
def create_notice(notice: Notice):
    out = generate_section_79_notice(notice, Path("data/evidence/notices"))
    return {"notice_id": notice.notice_id, "file_path": str(out)}
