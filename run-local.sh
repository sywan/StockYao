#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import fastapi,uvicorn,httpx' 2>/dev/null; then
  .venv/bin/python -m pip install -r backend/requirements.lock
fi
if [ ! -d frontend/node_modules ]; then (cd frontend && npm ci); fi
if [ ! -f .env ]; then cp .env.example .env; fi
export PYTHONPATH="$PWD/backend"
export DATA_DIR="$PWD/data"
export TZ=Asia/Taipei
export API_TARGET=http://127.0.0.1:8000
mkdir -p data/logs
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
api_pid=$!
(cd frontend && npm run dev -- --host 127.0.0.1) &
front_pid=$!
trap 'kill "$api_pid" "$front_pid" 2>/dev/null || true' EXIT INT TERM
printf '\n妖股雷達 · Stock Yao Scout\n開啟 http://localhost:5173\n按 Ctrl+C 結束兩個服務。\n\n'
wait "$api_pid" "$front_pid"
