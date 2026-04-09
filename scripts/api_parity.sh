#!/usr/bin/env bash
# scripts/api_parity.sh — diff legacy FastAPI vs new Django responses.
#
# Assumes:
#   - Legacy app running on $OLD_BASE  (default http://localhost:8080)
#   - New Django app running on $NEW_BASE  (default http://localhost:8000)
#   - Same auth password in $OVERVIEW_AUTH_PASSWORD
#
# For each endpoint, fetches both, jq-normalizes the JSON (so key order
# doesn't matter), and diffs them. Exits non-zero on the first mismatch.
#
# Usage:
#   OLD_BASE=http://localhost:8080 NEW_BASE=http://localhost:8000 \
#     OVERVIEW_AUTH_PASSWORD=dev-password ./scripts/api_parity.sh

set -euo pipefail

OLD_BASE="${OLD_BASE:-http://localhost:8080}"
NEW_BASE="${NEW_BASE:-http://localhost:8000}"
PW="${OVERVIEW_AUTH_PASSWORD:-}"

if [[ -z "$PW" ]]; then
  echo "OVERVIEW_AUTH_PASSWORD must be set" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is required (brew install jq)" >&2
  exit 1
fi

ENDPOINTS=(
  "/api/v1/health"
  "/api/v1/sync-status"
  "/api/v1/customers?limit=200"
  "/api/v1/servers?limit=200"
  "/api/v1/resources?limit=200"
  "/api/v1/services?limit=200"
  "/api/v1/providers"
  "/api/v1/server-types"
  "/api/v1/optimizations?limit=200"
  "/api/v1/trends?limit=200"
  "/api/probe-targets/http_2xx"
  "/api/probe-targets/tcp_connect"
  "/api/probe-targets/icmp"
)

mismatches=0
for ep in "${ENDPOINTS[@]}"; do
  old=$(curl -sf -H "Authorization: Bearer $PW" "$OLD_BASE$ep" | jq -S '.' || echo "ERR")
  new=$(curl -sf -H "Authorization: Bearer $PW" "$NEW_BASE$ep" | jq -S '.' || echo "ERR")
  if [[ "$old" != "$new" ]]; then
    echo "✗ $ep — DIFFERS"
    diff <(echo "$old") <(echo "$new") | head -40
    mismatches=$((mismatches + 1))
  else
    echo "✓ $ep"
  fi
done

if [[ $mismatches -gt 0 ]]; then
  echo ""
  echo "$mismatches endpoint(s) differ — fix before cutover."
  exit 1
fi
echo ""
echo "All endpoints match. Safe to cut over."
