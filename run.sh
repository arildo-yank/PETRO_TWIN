#!/usr/bin/env bash
# Convenience launcher: starts the FastAPI backend and the Vite frontend.
set -e
cd "$(dirname "$0")"

( cd backend && [ -d .venv ] || python3 -m venv .venv
  source .venv/bin/activate && pip install -q -r requirements.txt
  uvicorn app.main:app --port 8000 ) &

( cd frontend && [ -d node_modules ] || npm install
  npm run dev ) &

wait
