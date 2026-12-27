#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "[setup] Setting up Python virtual environment (.venv)..."
if command -v uv >/dev/null 2>&1; then
  uv venv .venv --python 3.12 --allow-existing
  uv pip install --python .venv/bin/python -r backend/requirements.txt
else
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "[setup] Created .env from .env.example"
fi

if [ -d "frontend" ] && command -v npm >/dev/null 2>&1; then
  echo "[setup] Installing frontend dependencies..."
  (cd frontend && npm install)
fi

OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:7b}"
if command -v ollama >/dev/null 2>&1; then
  echo "[setup] Checking Ollama model ($OLLAMA_MODEL)..."
  if curl -sf "${OLLAMA_URL:-http://localhost:11434}/api/tags" >/dev/null 2>&1; then
    ollama pull "$OLLAMA_MODEL" || echo "[setup] Warning: could not pull $OLLAMA_MODEL (check internet/Ollama)"
  else
    echo "[setup] Ollama server not running. Start it with 'ollama serve' and run 'ollama pull $OLLAMA_MODEL'."
  fi
else
  echo "[setup] Warning: ollama CLI not found on PATH."
fi

echo "[setup] Verifying Obscura + Rustwright browser stack..."
PYTHONPATH=. .venv/bin/python -c "
import httpx
import rustwright
from backend.core.browsers import capture, fetch_first_pass, capture_chromium
print('[setup] Obscura (httpx) & Rustwright ready:', rustwright.__name__)
"

echo "[setup] Seeding SQLite database..."
PYTHONPATH=. .venv/bin/python scripts/seed_db.py

echo "[setup] Done."
