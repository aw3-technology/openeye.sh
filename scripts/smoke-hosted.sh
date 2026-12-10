#!/usr/bin/env bash
# Smoke-test the hosted site, API and MCP server. Read-only, no API key, no credits.
#   scripts/smoke-hosted.sh [base-url]     (default https://openeye.sh)
# Used by the nightly CI job and after each production deploy.
set -uo pipefail
BASE="${1:-https://openeye.sh}"
fail=0

check() { # name expected-status actual-status
  if [ "$2" = "$3" ]; then echo "ok   $1 ($3)"; else echo "FAIL $1: expected $2, got $3"; fail=1; fi
}
status() { curl -sS -o /dev/null -m 20 -w '%{http_code}' "$@" || echo 000; }

check "GET /" 200 "$(status "$BASE/")"
check "GET /login" 200 "$(status "$BASE/login")"
check "GET /v1/models" 200 "$(status "$BASE/v1/models")"
check "GET /openapi.json" 200 "$(status "$BASE/openapi.json")"
check "GET /llms.txt" 200 "$(status "$BASE/llms.txt")"
check "GET /api/auth/get-session" 200 "$(status "$BASE/api/auth/get-session")"
check "POST /v1/detect without key" 401 "$(status -X POST -H 'Content-Type: application/json' \
  -d '{"image_url":"https://openeye.sh/og-image.png"}' "$BASE/v1/detect")"
check "OPTIONS /mcp (CORS preflight)" 204 "$(status -X OPTIONS -H 'Origin: https://example.com' \
  -H 'Access-Control-Request-Method: POST' "$BASE/mcp")"

tools=$(curl -sS -m 20 -X POST "$BASE/mcp" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' || true)
if grep -q '"openeye_api_detect"' <<<"$tools"; then echo "ok   MCP tools/list"; else
  echo "FAIL MCP tools/list: ${tools:0:300}"; fail=1; fi

exit $fail
