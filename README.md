# Cyber-Patrol

Cybercrime complaint triage, indicator correlation, evidence integrity verification, relationship clustering, and officer-gated draft notice generation platform built with **FastAPI**, **SQLite**, **APScheduler**, **Rustwright/httpx**, and **Next.js**.

> **Honesty / Prototype Scope Notice:** The current backend orchestrates triage using a **compiled LangGraph `StateGraph`** (`backend/core/graph.py`), with **deterministic regex extraction and keyword-based fraud classification** (live Ollama LLM inference is **not** yet wired in). Risk scores are weighted heuristic indicators for investigator prioritization and **do not prove fraud**.

## Architecture Overview

1. **Complaint Ingestion (`POST /api/upload/`)** — Accepts a Pydantic `Complaint` payload from `contracts/schemas.py`, extracts URL/UPI/phone indicators via regex, merges caller-supplied indicators (deduplicating on `(type, normalized value)`), and runs exact `blacklist` correlation.
2. **Rule-Based Classification & Scoring (`backend/ai/classifier.py`, `backend/core/scorer.py`)** — Assigns a preliminary fraud category with keyword/indicator explanation and computes `overall_risk` and `payment_risk` from `contracts/scoring_config.json`.
3. **SQLite Persistence (`backend/core/db.py`)** — Stores `complaints`, `complaint_indicators`, `risk_assessments`, `verifications`, `blacklist`, `monitored_targets`, and `monitor_alerts` with `PRAGMA foreign_keys = ON` and transactional upserts.
4. **Evidence Relationship Clustering (`backend/core/clustering.py`)** — Links complaints only when they share exact concrete indicators (`upi_id`, `phone`, `email`, `crypto`, `domain`, `url`). Never links complaints by shared hosting or IP address alone.
5. **Investigator Verification & Draft Notices (`backend/api/routes/verify.py`, `backend/api/routes/notices.py`)** — Officers can mark targets as `verified_fraud`, `false_positive`, or `needs_review`. Generating a local plain-text **DRAFT** Section 79(3)(b) notice is blocked (`HTTP 409`) until the target is `verified_fraud`. Notices are never auto-dispatched.
6. **Evidence Integrity (`backend/core/evidence.py`)** — Generates and verifies SHA-256 hashes for captured HTML/PNG artifacts and manifest JSON (`verify_evidence_manifest`). Plain SHA-256 hashes support local integrity checking and do **not** alone constitute cryptographic/legal chain-of-custody.
7. **Passive Fetching & Periodic Monitoring (`backend/core/browsers/`, `backend/core/monitor.py`)** — `obscura` (`httpx`) and `rustwright` enforce request timeouts, disallow `file://` URLs, validate public HTTP(S) destinations (including redirect hops) against loopback/private/link-local SSRF targets, and support `OFFLINE_REPLAY_MODE=true` cached snapshots. `APScheduler` runs periodic target re-scans with per-target error isolation.

## Project Structure

- `contracts/` — Shared Pydantic schemas (`schemas.py`) and configurable risk weights (`scoring_config.json`)
- `backend/ai/` — Regex indicator extractor, keyword-based classifier, QR decoder stub, and prompt draft (`prompts/triage_v1.txt`)
- `backend/core/` — Database schema, sequential triage pipeline, clustering, SHA-256 evidence manifests, draft notice generator, risk scorer, browser helpers, and APScheduler monitor
- `backend/api/` — FastAPI app (`main.py`) and route modules (`upload`, `clusters`, `verify`, `notices`, `config`, `monitor`)
- `backend/tests/` — Isolated pytest suite (`test_smoke.py`, `test_browser_and_replay.py`, `test_workflow_and_security.py`)
- `frontend/` — Next.js 15 + React 19 + Tailwind CSS 3.4 investigator console (`/`, `/upload`, `/verify`, `/clusters`, `/settings`)
- `scripts/` — Setup (`setup.sh`), local runner (`run_local.sh`), and synthetic DB seeding (`seed_db.py`)
- `data/` — Seed CSV/JSON files, cached offline snapshots (`data/seed/cached_snapshots/`), and gitignored runtime DB/evidence directories

## Implemented Features

- **LangGraph `StateGraph` orchestration:** Compiled 7-node workflow (`validate_complaint`, `extract_indicators`, `blacklist_correlation`, `classify_fraud`, `assess_risk`, `persist_investigation`, `finalize_investigation`) with typed `InvestigationState` and conditional routing for validation/errors/empty-indicator paths.
- Complaint submission, validation, indicator extraction (URL, UPI ID, phone), and caller-supplied indicator merging with deduplication.
- Exact `(indicator_type, indicator_value)` blacklist matching emitting `blacklist_hit` without inventing unsupported flags.
- Deterministic keyword-based fraud classification with evidence-grounded, preliminary explanations.
- Configurable weighted risk scoring (`contracts/scoring_config.json`).
- Transactional SQLite persistence across `complaints`, `complaint_indicators`, and `risk_assessments` with repeat-submission upsert/replacement (no duplicate indicators).
- Investigation listing and detail endpoints (`GET /api/upload/`, `GET /api/upload/{complaint_id}`).
- Officer verification workflow (`GET/POST /api/verify/`) syncing `verifications` and `risk_assessments.status`.
- Approval-gated plain-text **DRAFT** Section 79(3)(b) notice generation (`POST /api/notices/`) with filename sanitization and path-containment checks.
- Evidence-based complaint clustering (`GET /api/clusters/`) returning nodes, shared-indicator edges, and connected components.
- SHA-256 evidence manifest creation and tamper-detection verification (`create_evidence_manifest`, `verify_evidence_manifest`).
- SSRF / private-network / `file://` URL validation, redirect-hop validation, and TLS verification enabled by default in `obscura.py`.
- APScheduler periodic monitoring with per-target error isolation and manual re-scan endpoint.
- Offline Replay Mode for pre-cached demo snapshots (`OFFLINE_REPLAY_MODE=true`).
- Investigator frontend pages wired to the backend API (dashboard, upload, verify queue + draft notice modal, clusters, settings).

## Known Limitations / Incomplete Items

- **No active local LLM integration yet:** `backend/ai/classifier.py` uses deterministic keyword rules; Ollama is not called.
- **QR/UPI decoding is a stub:** `backend/ai/qr_decoder.py` returns empty strings.
- **Domain intelligence enrichment is a stub:** `backend/core/domain_intel.py` returns `None`/empty fields (no WHOIS/ASN/SSL issuer lookup).
- **Cloaking diff is a simple HTML inequality check:** `backend/core/cloaking.py` compares stripped desktop vs. mobile HTML strings rather than semantic DOM similarity.
- **Notices are plain-text `.txt` drafts only:** DOCX/PDF generation and automated dispatch are not implemented.
- **No authentication / RBAC:** Investigator and officer endpoints do not enforce login or user roles; intended for local/demo hackathon use only.
- **No cryptographic chain-of-custody:** SHA-256 manifests lack digital signatures, WORM storage, and RFC 3161 trusted timestamps.
- **No CSV bulk upload API:** `POST /api/upload/` ingests one JSON `Complaint` at a time (use `scripts/seed_db.py` for bulk synthetic seeding).
- **Frontend build verification pending on a Node.js host:** Node.js/npm was not installed in the review environment, so `npm install && npm run build` must be run on a machine with Node.js before final demo/submission.

## Setup & Running Locally

### Windows PowerShell

```powershell
# 1. From cyber-patrol/, copy environment config if needed
Copy-Item .env.example .env

# 2. (Optional) Seed synthetic complaints, blacklist entries, and monitor targets
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe scripts\seed_db.py

# 3. Start FastAPI backend on http://localhost:8000
$env:PYTHONPATH = "."
.\.venv\Scripts\uvicorn.exe backend.api.main:app --reload --host 127.0.0.1 --port 8000

# 4. In a second terminal (requires Node.js 18+/20+ and npm):
cd frontend
npm install
npm run dev
```

### Linux / macOS (Bash)

```bash
cp .env.example .env
bash scripts/setup.sh
bash scripts/run_local.sh
```

## Environment Variables

Defined in `.env.example` (plus optional backend tuning vars):

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | Runtime environment label |
| `OFFLINE_REPLAY_MODE` | `false` | When `true`, `obscura`/`rustwright` serve cached snapshots from `data/seed/cached_snapshots/` instead of making live requests |
| `DB_PATH` | `./data/patrol.db` | Path to SQLite database file |
| `DATABASE_URL` | `sqlite:///./data/patrol.db` | Fallback SQLite URL if `DB_PATH` is unset |
| `EVIDENCE_DIR` | `./data/evidence` | Directory for captured artifacts and draft notices |
| `BROWSER_TIMEOUT_SEC` | `15` | Per-request timeout for fetching (clamped 5–30s) |
| `OBSCURA_VERIFY_SSL` | `true` | TLS certificate verification for `httpx` fetches |
| `MONITOR_INTERVAL_MIN` | `15` | APScheduler re-scan interval in minutes |
| `OLLAMA_URL` | `http://localhost:11434` | Reserved for future local LLM integration (currently unused) |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Reserved for future local LLM integration (currently unused) |
| `API_HOST` | `0.0.0.0` | API bind host |
| `API_PORT` | `8000` | API bind port |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed browser origins (`*` is ignored) |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend base URL used by the Next.js frontend |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check (`{"status": "ok"}`) |
| `POST` | `/api/upload/` | Ingest a `Complaint`, extract/merge indicators, correlate blacklist, classify, score, and persist |
| `GET` | `/api/upload/` | List persisted investigations with risk score, indicator count, and verification status (`?limit=50`) |
| `GET` | `/api/upload/{complaint_id}` | Fetch full details, indicators, risk assessment, and verification notes for one complaint |
| `GET` | `/api/clusters/` | Return nodes, exact shared-indicator edges, and connected clusters |
| `GET` | `/api/verify/` | List recorded officer verification decisions |
| `POST` | `/api/verify/` | Record `pending`, `verified_fraud`, `false_positive`, or `needs_review` and sync `risk_assessments.status` |
| `POST` | `/api/notices/` | Generate a local plain-text **DRAFT** Section 79(3)(b) notice (returns `409` unless target is `verified_fraud`) |
| `GET` | `/api/config/scoring` | Return weights and thresholds from `contracts/scoring_config.json` |
| `GET` | `/api/config/status` | Return honest non-secret runtime capability flags |
| `POST` | `/api/monitor/rescan` | Manually trigger a re-scan of targets in `monitored_targets` |
| `GET` | `/api/monitor/alerts` | Return recent alerts from `monitor_alerts` (`?limit=50`, clamped 1–500) |

## Safe Demo Workflow

Use a synthetic `.invalid` domain and test UPI ID (no live targets or real victim data):

```json
{
  "id": "DEMO-2026-0001",
  "source": "manual",
  "narrative": "Urgent KYC account freeze SMS directing victim to https://example-kyc-check.invalid or UPI sbikyc.verify@okaxis",
  "amount_inr": 25000,
  "indicators": [
    {
      "type": "domain",
      "value": "example-kyc-check.invalid",
      "confidence": 0.9,
      "source": "investigator",
      "metadata": {}
    }
  ]
}
```

1. Submit the complaint on `/upload` (or `POST /api/upload/`). If seeded with `scripts/seed_db.py`, `sbikyc.verify@okaxis` matches `blacklist` and triggers `blacklist_hit` (`overall_risk: 35.0`, `payment_risk: 21.0`).
2. Submit a second complaint sharing `sbikyc.verify@okaxis` and visit `/clusters` to see the exact shared-indicator edge.
3. Open `/verify`, select `DEMO-2026-0001`, record notes, and approve as `verified_fraud`.
4. Click **Draft Notice** to generate a local `.txt` draft under `data/evidence/notices/`.

## Test Results

Backend test run executed with isolated temporary SQLite databases and evidence directories:

```text
pytest backend/tests -v
23 passed, 2 warnings in 1.64s
```

Suites:
- `backend/tests/test_smoke.py` (5 passed) — extraction, scoring, persistence, exact blacklist matching, repeat-submission deduplication.
- `backend/tests/test_langgraph.py` (8 passed) — LangGraph `StateGraph` compilation, registered nodes, end-to-end state flow, empty-indicator conditional skip, invalid complaint routing, extraction/classification failure handling, repeat deduplication, and spy check confirming `POST /api/upload/` invokes `investigation_graph`.
- `backend/tests/test_browser_and_replay.py` (6 passed) — URL normalization, error codes, offline replay, Rustwright local `data:` capture + SHA-256 manifest, monitor scan/rescan endpoint.
- `backend/tests/test_workflow_and_security.py` (4 passed) — end-to-end API flow & notice approval gate, notice path traversal sanitization, manifest tamper detection, SSRF/`file://` blocking, and per-target rescan error isolation.
