#!/usr/bin/env bash
# One container, two processes: the read-only Lite API on loopback and the dashboard on
# $PORT. If either exits the container exits, so Cloud Run restarts a clean pair.
set -euo pipefail
: "${PORT:=8080}"
for name in LITE_READ_DSN LITE_RESEARCH_ROOT TRADE_PLATFORM_OPERATOR_TOKEN \
    TRADE_PLATFORM_DASHBOARD_VIEW_TOKEN TRADE_PLATFORM_SESSION_SECRET TRADE_PLATFORM_DASHBOARD_ORIGIN; do
  [ -n "${!name:-}" ] || { echo "missing_required_setting:${name}" >&2; exit 64; }
done
export TRADE_PLATFORM_LITE=1 TRADE_PLATFORM_API_BASE_URL=http://127.0.0.1:8000

python -m uvicorn trade_platform.terminal_lite_v1:create_lite_app --factory \
  --host 127.0.0.1 --port 8000 --workers 1 --limit-concurrency 32 --no-access-log &
api=$!
# Open $PORT only once the API answers, so Cloud Run never routes to a half-started pair.
for _ in $(seq 1 90); do
  python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/lite-ready', timeout=2).status == 200 else 1)" 2>/dev/null && break
  kill -0 "$api" 2>/dev/null || { echo "api_exited_during_startup" >&2; exit 1; }
  sleep 1
done
(cd /app/web && exec node node_modules/next/dist/bin/next start -H 0.0.0.0 -p "$PORT") &
web=$!
trap 'kill "$api" "$web" 2>/dev/null || true' TERM INT
wait -n "$api" "$web" || true
echo "child_exited_stopping_container" >&2
kill "$api" "$web" 2>/dev/null || true
exit 1
