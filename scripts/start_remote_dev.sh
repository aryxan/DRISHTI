#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f ".env" ]]; then
  echo "ERROR: .env not found. Copy .env.example to .env and set JWT_SECRET_KEY first."
  exit 1
fi

WITH_MOCK_AI=false
if [[ "${1:-}" == "--with-mock-ai" ]]; then
  WITH_MOCK_AI=true
fi

AI_PID=""
cleanup() {
  if [[ -n "$AI_PID" ]]; then
    kill "$AI_PID" 2>/dev/null || true
    wait "$AI_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

if [[ "$WITH_MOCK_AI" == "true" ]]; then
  echo "[DRISHTI] Starting mock AI service on 127.0.0.1:8001..."
  python3 -m uvicorn tests.mock_ai_service:app --host 127.0.0.1 --port 8001 --log-level warning &
  AI_PID=$!
fi

echo ""
echo "=== DRISHTI Fresh Dev JWTs ==="
python3 scripts/mint_tokens.py
echo "=============================="
echo ""
echo "To expose ONLY the backend API (:8000) to remote teammates (never expose camera/RTSP or DB ports):"
echo "  cloudflared tunnel --url http://127.0.0.1:8000"
echo ""
echo "[DRISHTI] Starting FastAPI backend on 127.0.0.1:8000..."
exec python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
