#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
for component in server worker; do
  echo
  echo "========== Agent_Eva $component tests =========="
  if [[ ! -x "$ROOT/$component/.venv/bin/python" ]]; then
    echo "Missing $component virtual environment. Run ./agent_eva.sh setup first." >&2
    exit 1
  fi
  (cd "$ROOT/$component" && .venv/bin/python -m pytest -v)
done
echo
 echo "All Agent_Eva test suites passed."
