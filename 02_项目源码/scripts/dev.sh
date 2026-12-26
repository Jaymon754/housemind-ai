#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d ../.venv ]; then
  echo "Run make install from the workspace root first" >&2
  exit 1
fi
../.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
cd frontend
pnpm dev
