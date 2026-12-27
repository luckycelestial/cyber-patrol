#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
elif [ -f ".env.example" ]; then
  set -a
  # shellcheck disable=SC1091
  source .env.example
  set +a
fi

export PYTHONPATH="${PYTHONPATH:-.}"

OLLAMA_URL="${OLLAMA_URL:-http://localhost:11434}"
if curl -sf "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  echo "[run_local] Ollama reachable at $OLLAMA_URL"
else
  echo "[run_local] Warning: Ollama not reachable at $OLLAMA_URL (OK if OFFLINE_REPLAY_MODE=true)"
fi

UVICORN_BIN="uvicorn"
if [ -x ".venv/bin/uvicorn" ]; then
  UVICORN_BIN=".venv/bin/uvicorn"
fi

echo "[run_local] Starting FastAPI backend + APScheduler on :8000..."
"$UVICORN_BIN" backend.api.main:app --reload --host 0.0.0.0 --port 8000 &
BACK_PID=$!

echo "[run_local] Starting Next.js frontend on :3000..."
(cd frontend && npm run dev) &
FRONT_PID=$!

trap 'kill $BACK_PID $FRONT_PID 2>/dev/null || true' EXIT
wait
