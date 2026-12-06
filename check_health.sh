#!/usr/bin/env bash
set -euo pipefail
URL="${AGENT_EVA_HEALTH_URL:-http://127.0.0.1:8765/health}"
if ! command -v curl >/dev/null; then echo "curl is required." >&2; exit 1; fi
printf 'Checking %s ...\n' "$URL"
curl --fail --silent --show-error "$URL"
echo
