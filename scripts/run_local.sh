#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH="${PYTHONPATH:-.}"

echo "[run_local] Starting FastAPI backend on :8000..."
uvicorn backend.api.main:app --reload --host 0.0.0.0 --port 8000 &
BACK_PID=$!

echo "[run_local] Starting Next.js frontend on :3000..."
(cd frontend && npm run dev) &
FRONT_PID=$!

trap 'kill $BACK_PID $FRONT_PID 2>/dev/null || true' EXIT
wait
