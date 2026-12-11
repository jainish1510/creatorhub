#!/usr/bin/env bash
# Linux/macOS development helper. Windows users: use setup.bat / start.bat.
#   ./scripts/dev.sh setup   create .venv, install packages, build the UI
#   ./scripts/dev.sh start   run the built app on http://127.0.0.1:8765
#   ./scripts/dev.sh dev     backend (CH_DEV=1) + Vite dev server on :5173
#   ./scripts/dev.sh test    backend + frontend tests
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-start}" in
  setup)
    python3 -m venv .venv && . .venv/bin/activate
    pip install -r backend/requirements.txt -r backend/requirements-dev.txt
    (cd frontend && npm install --no-audit --no-fund && npm run build)
    echo "Optional: pip install -r backend/requirements-ai.txt   (faster-whisper, piper-tts)" ;;
  start) . .venv/bin/activate; cd backend && python run.py ;;
  dev)
    . .venv/bin/activate
    (cd backend && CH_DEV=1 python run.py --no-browser) &
    BACK=$!; trap 'kill $BACK 2>/dev/null' EXIT
    (cd frontend && npm run dev) ;;
  test)
    . .venv/bin/activate
    (cd backend && python -m pytest -q)
    (cd frontend && npx tsc --noEmit && npx vitest run) ;;
  *) echo "usage: $0 {setup|start|dev|test}"; exit 1 ;;
esac
