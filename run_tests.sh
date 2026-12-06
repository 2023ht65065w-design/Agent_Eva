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

if command -v node >/dev/null 2>&1; then
  echo
  echo "========== Agent_Eva VS Code extension tests =========="
  (cd "$ROOT/vscode-extension" && npm test)
else
  echo "WARNING: Node.js not found; skipped VS Code extension tests."
fi

echo
echo "All available Agent_Eva test suites passed."
