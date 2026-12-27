"""MOCK FastAPI officer console wrapping Member 1's REAL M1-M5 modules.

Strictly for Level 3 Playwright testing because Member 2/3 UIs are placeholders.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ai.classifier import classify_fraud_detailed
from backend.ai.cloaking import compare_captures
from backend.ai.extractor import extract_from_row
from backend.ai.feedback import load_store, record_decision, retrieve_few_shot, seed_from_json
from backend.ai.llm_client import CLOUD_DEV_WARNING, get_llm_client
from backend.ai.qr_decoder import decode_qr_detailed
from contracts.schemas import CaptureSnapshot, ExtractionResult

MOCK_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = REPO_ROOT / "data" / "fixtures"
FEEDBACK_STORE = Path(
    os.getenv(
        "MOCK_UI_FEEDBACK_STORE",
        str(REPO_ROOT / "data" / "evidence" / "eval_results" / "mock_ui_feedback_store.json"),
    )
)

app = FastAPI(title="MOCK OFFICER UI - Member 1 Level 3 Harness")

# In-memory uploaded cases keyed by complaint_id
CASES: Dict[str, Dict[str, Any]] = {}
REVIEW_STATUS: Dict[str, str] = {}


def _ensure_store_seeded() -> None:
    FEEDBACK_STORE.parent.mkdir(parents=True, exist_ok=True)
    if not FEEDBACK_STORE.exists():
        seed_from_json(str(FIXTURES_DIR / "feedback_seed.json"), store_path=str(FEEDBACK_STORE))


class FeedbackReq(BaseModel):
    target_id: str
    decision: str
    upi_ids: List[str] = []
    domains: List[str] = []
    claimed_brand: str | None = None
    narrative: str = ""
    fraud_type: str | None = None


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = (MOCK_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


def _mock_llm_timeout() -> float:
    raw = os.getenv("MOCK_UI_LLM_TIMEOUT", "").strip()
    if raw:
        try:
            return float(raw)
        except ValueError:
            pass
    return 30.0 if os.getenv("LLM_BACKEND", "ollama").strip().lower() == "groq" else 2.0


@app.get("/mock/status")
def mock_status() -> JSONResponse:
    backend = os.getenv("LLM_BACKEND", "ollama").strip().lower()
    is_groq = backend == "groq"
    dev_allowed = os.getenv("DEV_ALLOW_CLOUD_LLM", "").strip() == "1"
    model = (
        os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        if is_groq
        else os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    )
    return JSONResponse(
        {
            "llm_backend": backend,
            "llm_model": model,
            "cloud_dev_only": is_groq and dev_allowed,
            "dev_allow_cloud_llm": dev_allowed,
            "warning": CLOUD_DEV_WARNING if is_groq else None,
        }
    )


@app.post("/mock/upload-csv")
async def upload_csv(file: UploadFile = File(...)) -> JSONResponse:
    _ensure_store_seeded()
    raw = (await file.read()).decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    llm_client = get_llm_client(timeout=_mock_llm_timeout(), max_retries=1)
    llm_ok = llm_client.is_available()
    results = []
    for row in rows:
        cid = row.get("complaint_id") or f"ROW-{len(CASES)+1}"
        # Use LLM only when backend reports available; otherwise deterministic regex pass
        ext = extract_from_row(row, use_llm=llm_ok, llm_client=llm_client)
        item = {
            "complaint_id": cid,
            "row": row,
            "extraction": ext.model_dump(mode="json"),
        }
        CASES[cid] = item
        llm_added = sum(1 for ind in ext.indicators if ind.method.value == "llm")
        results.append(
            {
                "complaint_id": cid,
                "indicator_count": len(ext.indicators),
                "llm_added_count": llm_added,
                "llm_rejected_count": len(ext.rejected_llm_candidates),
                "degraded": ext.degraded,
                "degradation_reason": ext.degradation_reason,
                "llm_used": ext.llm_used,
                "llm_model": ext.llm_model,
                "indicators": [ind.model_dump(mode="json") for ind in ext.indicators],
            }
        )
    return JSONResponse(
        {
            "cases": results,
            "total": len(results),
            "llm_backend": llm_client.backend,
            "llm_model": llm_client.model,
            "cloud_dev_only": llm_client.cloud_dev_only,
            "total_llm_added": sum(r["llm_added_count"] for r in results),
            "total_llm_rejected": sum(r["llm_rejected_count"] for r in results),
            "degraded_cases": sum(1 for r in results if r["degraded"]),
        }
    )


@app.get("/mock/cases/{complaint_id}")
def get_case(complaint_id: str) -> JSONResponse:
    _ensure_store_seeded()
    item = CASES.get(complaint_id)
    if not item:
        return JSONResponse({"error": "case_not_found"}, status_code=404)

    row = item["row"]
    if item.get("extraction"):
        ext = ExtractionResult(**item["extraction"])
    else:
        ext = extract_from_row(row, use_llm=False)
    few_shot = retrieve_few_shot(
        upi_ids=[i.value for i in ext.indicators if i.type.value == "upi_id"],
        domains=[i.value for i in ext.indicators if i.type.value == "domain"],
        narrative=row.get("narrative", ""),
        store_path=str(FEEDBACK_STORE),
    )
    llm_client = get_llm_client(timeout=_mock_llm_timeout(), max_retries=1)
    cls = classify_fraud_detailed(
        row.get("narrative", ""),
        ext.indicators,
        few_shot_examples=few_shot,
        llm_client=llm_client,
    )
    # Attach qr_upi_mismatch.png for SYN-2026-0001 demo scenario
    qr_path = FIXTURES_DIR / "qr" / "qr_upi_mismatch.png"
    qr = decode_qr_detailed(
        str(qr_path),
        claimed_brand=cls.claimed_brand or "DemoBank Official",
        use_llm=True,
        llm_client=llm_client,
    )
    status = REVIEW_STATUS.get(complaint_id, "pending")
    return JSONResponse(
        {
            "complaint_id": complaint_id,
            "narrative": row.get("narrative", ""),
            "indicators": [i.model_dump(mode="json") for i in ext.indicators],
            "classification": cls.model_dump(mode="json"),
            "qr": qr.model_dump(mode="json"),
            "review_status": status,
            "notice_unlocked": status in {"verified_fraud", "false_positive"},
            "few_shot_hits": [
                {
                    "example_id": h["example_id"],
                    "decision": str(h["decision"]),
                    "label_text": h["label_text"],
                    "score": round(float(h["score"]), 2),
                    "match_reasons": h["match_reasons"],
                }
                for h in few_shot
            ],
        }
    )


@app.get("/mock/cloaking")
def get_cloaking() -> JSONResponse:
    snap_dir = FIXTURES_DIR / "snapshots"
    out = {}
    for prefix in ("cloaked", "benign_responsive"):
        d = json.loads((snap_dir / f"{prefix}_desktop.json").read_text(encoding="utf-8"))
        m = json.loads((snap_dir / f"{prefix}_mobile.json").read_text(encoding="utf-8"))
        if d.get("screenshot_path"):
            d["screenshot_path"] = str(REPO_ROOT / d["screenshot_path"])
        if m.get("screenshot_path"):
            m["screenshot_path"] = str(REPO_ROOT / m["screenshot_path"])
        res = compare_captures(CaptureSnapshot(**d), CaptureSnapshot(**m))
        out[prefix] = res.model_dump(mode="json")
    return JSONResponse(out)


@app.post("/mock/feedback")
def post_feedback(req: FeedbackReq) -> JSONResponse:
    _ensure_store_seeded()
    ex = record_decision(
        req.target_id,
        req.decision,
        upi_ids=req.upi_ids,
        domains=req.domains,
        claimed_brand=req.claimed_brand,
        narrative=req.narrative,
        fraud_type=req.fraud_type,
        store_path=str(FEEDBACK_STORE),
    )
    # Unlock SYN-2026-0001 notice once an officer verdict is recorded for its UPI
    if req.target_id == "demokyc@okexample":
        REVIEW_STATUS["SYN-2026-0001"] = ex.decision.value
    store_items = load_store(str(FEEDBACK_STORE))
    retrieval = retrieve_few_shot(
        upi_ids=req.upi_ids,
        domains=req.domains,
        claimed_brand=req.claimed_brand,
        narrative=req.narrative,
        store_path=str(FEEDBACK_STORE),
        k=5,
    )
    return JSONResponse(
        {
            "saved": ex.model_dump(mode="json"),
            "store_count": len(store_items),
            "retrieval_hits": [
                {
                    "example_id": h["example_id"],
                    "target_id": h["example"].target_id if hasattr(h["example"], "target_id") else h["example"].get("target_id"),
                    "decision": str(h["decision"]),
                    "label_text": h["label_text"],
                    "score": round(float(h["score"]), 2),
                    "match_reasons": h["match_reasons"],
                }
                for h in retrieval
            ],
            "syn_2026_0001_review_status": REVIEW_STATUS.get("SYN-2026-0001", "pending"),
            "notice_unlocked": REVIEW_STATUS.get("SYN-2026-0001", "pending") in {"verified_fraud", "false_positive"},
        }
    )


@app.get("/mock/feedback-store")
def get_feedback_store() -> JSONResponse:
    _ensure_store_seeded()
    items = load_store(str(FEEDBACK_STORE))
    return JSONResponse(
        {
            "count": len(items),
            "items": [i.model_dump(mode="json") if hasattr(i, "model_dump") else i for i in items],
        }
    )
