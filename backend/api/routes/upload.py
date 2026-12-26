from fastapi import APIRouter
from contracts.schemas import Complaint
from backend.core.graph import run_triage_pipeline

router = APIRouter()


@router.post("/")
def ingest_complaint(complaint: Complaint):
    return run_triage_pipeline(complaint.id, complaint.narrative)
