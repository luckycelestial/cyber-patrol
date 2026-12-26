#!/usr/bin/env bash
set -euo pipefail

echo "[setup] Installing Python dependencies..."
pip install -r backend/requirements.txt

echo "[setup] Seeding SQLite database..."
python3 scripts/seed_db.py

if [ -d "frontend" ] && command -v npm >/dev/null 2>&1; then
  echo "[setup] Installing frontend dependencies..."
  (cd frontend && npm install)
fi

echo "[setup] Done."
