#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -d .venv ]]; then
  echo "Run ./setup.sh first." >&2
  exit 1
fi
. .venv/bin/activate
export AGENT_EVA_HOST="${AGENT_EVA_HOST:-127.0.0.1}"
export AGENT_EVA_PORT="${AGENT_EVA_PORT:-8765}"
exec python -m uvicorn agent_eva_server.main:app --host "$AGENT_EVA_HOST" --port "$AGENT_EVA_PORT"
