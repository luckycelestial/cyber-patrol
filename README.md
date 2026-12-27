# Cyber-Patrol

AI-assisted cybercrime triage, evidence preservation, infrastructure clustering, and Section 79(3)(b) takedown notice generation platform. Runs **100% locally** with **Obscura + Rustwright** dual browser capture, **APScheduler** periodic monitoring, and **Offline Replay Mode**.

## Project Structure

- `contracts/` — Shared Pydantic schemas and configurable scoring weights (`scoring_config.json`)
- `backend/ai/` — Indicator extraction, LLM fraud classification, QR/UPI decoding, and versioned prompts
- `backend/core/` — LangGraph pipeline, SQLite persistence, browser capture (`obscura`, `rustwright`), cloaking diff, domain intel, clustering, SHA-256 evidence chain, risk scorer, Section 79(3)(b) notice generator, and `APScheduler` periodic monitor
- `backend/api/` — FastAPI application and route modules (`/api/upload`, `/api/clusters`, `/api/verify`, `/api/notices`, `/api/config`, `/api/monitor`)
- `frontend/` — Next.js + React + Tailwind CSS analyst console
- `scripts/` — One-command setup (`setup.sh`), local runner (`run_local.sh`), and DB seeding (`seed_db.py`)
- `data/` — Seed datasets (`data/seed/`), cached offline snapshots (`data/seed/cached_snapshots/`), and runtime evidence/SQLite storage

## Quick Start

```bash
# 1. Copy environment variables
cp .env.example .env

# 2. Run one-command setup (creates .venv, installs deps, verifies browsers, seeds SQLite)
bash scripts/setup.sh

# 3. Start backend + frontend + scheduler locally
bash scripts/run_local.sh
```

## Offline Replay Mode (Demo Fallback)

If venue Wi-Fi drops or a phishing domain goes offline:
1. Set `OFFLINE_REPLAY_MODE=true` in `.env` and restart `./scripts/run_local.sh`.
2. Both `obscura` and `rustwright` will serve pre-cached snapshots (HTML, PNG screenshots, and metadata) from `data/seed/cached_snapshots/`.
3. Upload `data/seed/sample_ncrp_complaints.csv` to demonstrate obfuscated URLs, typosquatting, `DNS_FAILURE` logging, embedded UPI QR decoding (`rahulkumar98@ybl`), desktop-vs-mobile cloaking (`quick-rewards-blog.online`), syndicate clustering, and low-risk false positives.

## Periodic Monitoring & Re-scan

- `APScheduler` runs background re-scans on tracked domains in `monitored_targets` and records changes in `monitor_alerts`.
- Trigger an immediate demo re-scan via `POST /api/monitor/rescan` and view alerts via `GET /api/monitor/alerts`.

## Running Tests

```bash
PYTHONPATH=. .venv/bin/pytest backend/tests
```
