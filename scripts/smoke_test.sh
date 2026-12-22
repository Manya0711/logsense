#!/usr/bin/env bash
# End-to-end check of a running Compose stack, through nginx as a browser would reach it.
#   docker compose up -d --build --wait && scripts/smoke_test.sh
set -euo pipefail

BASE="${BASE_URL:-http://localhost:${WEB_PORT:-8080}}"
SAMPLE="${1:-datasets/samples/sample_app.log}"

fail() { echo "FAIL: $*" >&2; exit 1; }
# Read a field from JSON on stdin: json 'd["key"]'
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

echo "1. UI shell and client-side route"
curl -fsS "$BASE/" | grep -q '<div id="root"' || fail "index.html not served"
curl -fsS "$BASE/anomalies/1" | grep -q '<div id="root"' || fail "SPA fallback missing"

echo "2. API health through the proxy"
health=$(curl -fsS "$BASE/api/health")
[ "$(echo "$health" | json 'd["database"]')" = "ok" ] || fail "database not ok: $health"

echo "3. Trained model is loaded"
info=$(curl -fsS "$BASE/api/model/info")
[ "$(echo "$info" | json 'd["trained"]')" = "True" ] || fail "model not trained: $info"
echo "   model $(echo "$info" | json 'd["model_version"]'), threshold $(echo "$info" | json 'd["threshold"]')"

echo "4. Upload and background processing"
id=$(curl -fsS -F "file=@${SAMPLE};type=text/plain" "$BASE/api/logs/upload" | json 'd["id"]')
status=pending
for _ in $(seq 1 120); do
  status=$(curl -fsS "$BASE/api/logs/files/$id" | json 'd["status"]')
  [ "$status" = "completed" ] && break
  [ "$status" = "failed" ] && fail "processing failed: $(curl -fsS "$BASE/api/logs/files/$id")"
  sleep 1
done
[ "$status" = "completed" ] || fail "processing did not finish"
file=$(curl -fsS "$BASE/api/logs/files/$id")
echo "   $(echo "$file" | json 'd["parsed_count"]') entries, $(echo "$file" | json 'd["anomaly_count"]') anomalies, model $(echo "$file" | json 'd["model_version"]')"

echo "5. Data behind the pages"
total=$(curl -fsS "$BASE/api/dashboard/summary?file_id=$id" | json 'd["kpis"]["total_logs"]')
[ "$total" = "$(echo "$file" | json 'd["parsed_count"]')" ] || fail "dashboard total does not match the file"
aid=$(curl -fsS "$BASE/api/anomalies?file_id=$id&page_size=1" | json 'd["items"][0]["id"]')
src=$(curl -fsS -X POST "$BASE/api/anomalies/$aid/explain" | json 'd["source"]')
echo "   explanation source: $src"
curl -fsS "$BASE/api/reports/export?type=summary&format=pdf&file_id=$id" | head -c 4 | grep -q '%PDF' || fail "PDF export"

echo "6. Security headers"
headers=$(curl -fsSI "$BASE/")
echo "$headers" | grep -qi '^content-security-policy:' || fail "CSP header missing"
echo "$headers" | grep -qi '^x-content-type-options: nosniff' || fail "nosniff header missing"
if curl -fsSI "$BASE/api/health" | grep -qi '^server: uvicorn'; then fail "API server header leaks"; fi

echo "Smoke test passed."
