#!/usr/bin/env bash
# End-to-end check of a running Compose stack, through nginx as a browser would reach it.
#   docker compose up -d --build --wait && scripts/smoke_test.sh
set -euo pipefail

BASE="${BASE_URL:-http://localhost:${WEB_PORT:-8080}}"
SAMPLE="${1:-datasets/samples/sample_app.log}"

fail() {
  echo "FAIL: $*" >&2
  # Surface the reason as a GitHub annotation (visible without opening the log).
  [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error title=Smoke test::$*"
  exit 1
}
# Never pipe curl into a reader that stops early (grep -q, head): curl then dies
# of SIGPIPE and, with pipefail, a passing check reads as a failure. Capture first.
# Read a field from JSON on stdin: json 'd["key"]'
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

echo "1. UI shell and client-side route"
page=$(curl -fsS "$BASE/") || fail "GET / failed"
[[ "$page" == *'<div id="root"'* ]] || fail "index.html not served"
page=$(curl -fsS "$BASE/anomalies/1") || fail "GET /anomalies/1 failed"
[[ "$page" == *'<div id="root"'* ]] || fail "SPA fallback missing"

echo "2. API health through the proxy"
health=$(curl -fsS "$BASE/api/health") || fail "GET /api/health failed"
[ "$(echo "$health" | json 'd["database"]')" = "ok" ] || fail "database not ok: $health"

echo "3. Trained model is loaded"
info=$(curl -fsS "$BASE/api/model/info") || fail "GET /api/model/info failed"
[ "$(echo "$info" | json 'd["trained"]')" = "True" ] || fail "model not trained: $info"
echo "   model $(echo "$info" | json 'd["model_version"]'), threshold $(echo "$info" | json 'd["threshold"]')"

echo "4. Upload and background processing"
created=$(curl -sS -w '\n%{http_code}' -F "file=@${SAMPLE};type=text/plain" "$BASE/api/logs/upload") || fail "upload request failed"
[ "${created##*$'\n'}" = "202" ] || fail "upload returned ${created##*$'\n'}: ${created%$'\n'*}"
id=$(echo "${created%$'\n'*}" | json 'd["id"]')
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
tmp=$(mktemp)
curl -fsS -o "$tmp" "$BASE/api/reports/export?type=summary&format=pdf&file_id=$id" || fail "PDF export request failed"
[ "$(head -c 4 "$tmp")" = "%PDF" ] || fail "PDF export is not a PDF"
rm -f "$tmp"

echo "6. Security headers"
headers=$(curl -fsS -D - -o /dev/null "$BASE/") || fail "GET / headers failed"
grep -qi '^content-security-policy:' <<<"$headers" || fail "CSP header missing"
grep -qi '^x-content-type-options: nosniff' <<<"$headers" || fail "nosniff header missing"
api_headers=$(curl -fsS -D - -o /dev/null "$BASE/api/health") || fail "GET /api/health headers failed"
if grep -qi '^server: uvicorn' <<<"$api_headers"; then fail "API server header leaks"; fi

echo "Smoke test passed."
