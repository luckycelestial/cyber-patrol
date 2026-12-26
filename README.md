# Cyber-Patrol

AI-assisted cybercrime triage, evidence preservation, infrastructure clustering, and Section 79(3)(b) takedown notice generation platform.

## Project Structure

- `contracts/` — Shared Pydantic schemas and configurable scoring weights (`scoring_config.json`)
- `backend/ai/` — Indicator extraction, LLM fraud classification, QR/UPI decoding, and versioned prompts
- `backend/core/` — LangGraph pipeline, SQLite persistence, browser capture (`obscura`, `rustwright`), cloaking diff, domain intel, clustering, SHA-256 evidence chain, risk scorer, Section 79(3)(b) notice generator, and periodic monitor
- `backend/api/` — FastAPI application and route modules
- `frontend/` — Next.js + React + Tailwind CSS analyst console
- `scripts/` — One-command setup, local runner, and DB seeding
- `data/` — Seed datasets (`data/seed/`) and runtime evidence/SQLite storage

## Quick Start

```bash
# 1. Copy environment variables
cp .env.example .env

# 2. Run setup (installs deps, seeds SQLite)
bash scripts/setup.sh

# 3. Start backend + frontend locally
bash scripts/run_local.sh
```

## Running Tests

```bash
pytest backend/tests
```
