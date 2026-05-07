#!/usr/bin/env bash
set -euo pipefail

BASE="${API_BASE:-https://mlperf-endpoints-api-50577619532.us-central1.run.app}"
USER_ID="${USER_ID:-u_smoke}"
TOKEN=$(gcloud auth print-identity-token)
AUTH="Authorization: Bearer $TOKEN"

pass() { echo "  PASS: $*"; }
fail() { echo "  FAIL: $*"; exit 1; }
section() { echo; echo "━━━ $* ━━━"; }
check_status() {
    local expected=$1 actual=$2 label=$3
    [ "$actual" = "$expected" ] && pass "$label (HTTP $actual)" \
                                || fail "$label — expected $expected, got $actual"
}

# ── Health ────────────────────────────────────────────────────────────────────

section "Health"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/health" -H "$AUTH")
check_status 200 "$STATUS" "GET /health"

# ── Register user before creating runs ───────────────────────────────────────

SETUP_ORG="smoke-setup"
curl -sf -X POST "$BASE/users/" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"user_id\":\"$USER_ID\",\"organization\":\"$SETUP_ORG\"}" > /dev/null

# ── Runs ──────────────────────────────────────────────────────────────────────

section "Runs"

echo "POST /runs"
RUN=$(curl -sf -X POST "$BASE/runs?user_id=$USER_ID" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{
    "started_at": "2025-04-28T09:15:00",
    "finished_at": "2025-04-28T11:42:17",
    "system_info": {
      "cpu": "Intel Xeon W9-3595X",
      "gpu": "8x NVIDIA H100 SXM5 80GB",
      "memory_gb": 512,
      "os": "Ubuntu 22.04.4 LTS",
      "framework": "vllm==0.4.2"
    },
    "config": {
      "model": "meta-llama/Llama-3.1-8B-Instruct",
      "scenario": "llama-3.1-8b_vllm_perf",
      "concurrency": 4,
      "target_qps": 4.2,
      "dataset": "cnn_dailymail",
      "n_samples": 2000,
      "max_output_tokens": 128,
      "temperature": 0
    },
    "result_summary": {
      "qps": 4.2,
      "completed": 2000,
      "failed": 0,
      "elapsed_time_secs": 475.7,
      "latency_ms": {"min": 870.1, "max": 11470.3, "median": 927.3, "mean": 944.7, "p90": 1283.1, "p99": 2134.5, "std_dev": 400.6},
      "ttft_ms": {"min": 31.2, "max": 335.8, "median": 80.5, "mean": 80.9},
      "tpot_ms": {"median": 8.3, "mean": 8.7},
      "accuracy_scores": {"rouge1": 38.83, "rouge2": 15.96, "rougeL": 24.55, "rougeLsum": 35.88}
    },
    "archive_uri": "s3://mlperf-submissions/runs/2025-04/smoke/llama-3.1-8b_vllm_perf_concurrency4.tar.gz"
  }')
RUN_ID=$(echo "$RUN" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
pass "POST /runs → $RUN_ID"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/runs?user_id=$USER_ID" -H "$AUTH")
check_status 200 "$STATUS" "GET /runs"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/runs/$RUN_ID" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 200 "$STATUS" "GET /runs/{id}"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X PATCH "$BASE/runs/$RUN_ID/pin?user_id=$USER_ID" -H "$AUTH")
check_status 200 "$STATUS" "PATCH /runs/{id}/pin"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X PATCH "$BASE/runs/$RUN_ID/unpin?user_id=$USER_ID" -H "$AUTH")
check_status 200 "$STATUS" "PATCH /runs/{id}/unpin"

# auth checks
STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/runs/$RUN_ID" -H "$AUTH" -H "X-User-Id: u_other")
check_status 403 "$STATUS" "GET /runs/{id} wrong user → 403"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/runs/00000000-0000-0000-0000-000000000000" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 404 "$STATUS" "GET /runs/{id} not found → 404"

# ── Submissions ───────────────────────────────────────────────────────────────

section "Submissions"

echo "POST /submissions (invalid run_id)"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/submissions?user_id=$USER_ID" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"benchmark_version":"dev","division":"standardized","availability":"available","early_publish":false,"run_ids":["00000000-0000-0000-0000-000000000000"]}')
check_status 400 "$STATUS" "POST /submissions nonexistent run_id → 400"

echo "POST /submissions"
BV=$(git -C "$(dirname "$0")" rev-parse --short HEAD 2>/dev/null || echo dev)
SUB=$(curl -sf -X POST "$BASE/submissions?user_id=$USER_ID" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"benchmark_version\":\"$BV\",\"division\":\"standardized\",\"availability\":\"available\",\"early_publish\":false,\"run_ids\":[\"$RUN_ID\"]}")
SUB_ID=$(echo "$SUB" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
pass "POST /submissions → $SUB_ID"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/submissions?user_id=$USER_ID" -H "$AUTH")
check_status 200 "$STATUS" "GET /submissions"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/submissions/$SUB_ID?user_id=$USER_ID&include_runs=true" -H "$AUTH")
check_status 200 "$STATUS" "GET /submissions/{id}?include_runs=true"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/submissions/$SUB_ID?user_id=$USER_ID&include_runs=false" -H "$AUTH")
check_status 200 "$STATUS" "GET /submissions/{id}?include_runs=false"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X PATCH "$BASE/submissions/$SUB_ID?user_id=$USER_ID" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"status":"REVIEW_PENDING","pr_url":"https://github.com/mlcommons/submissions/pull/1","pr_number":1}')
check_status 200 "$STATUS" "PATCH /submissions/{id}"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/submissions/$SUB_ID?user_id=u_other" -H "$AUTH")
check_status 403 "$STATUS" "GET /submissions/{id} wrong user → 403"

# ── Orgs / Users ─────────────────────────────────────────────────────────────

section "Orgs / Users"

USER_ID2="${USER_ID}_2"
ORG="smoke-org"

echo "POST /users (user 1)"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/users/" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"user_id\":\"$USER_ID\",\"organization\":\"$ORG\"}")
check_status 201 "$STATUS" "POST /users/ (user 1)"

echo "POST /users (user 2)"
STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/users/" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"user_id\":\"$USER_ID2\",\"organization\":\"$ORG\"}")
check_status 201 "$STATUS" "POST /users/ (user 2)"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/users/" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"user_id\":\"$USER_ID\",\"organization\":\"$ORG\"}")
check_status 409 "$STATUS" "POST /users/ duplicate → 409"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/users/?organization=$ORG" -H "$AUTH")
check_status 200 "$STATUS" "GET /users?organization="

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/orgs/$ORG/runs" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 200 "$STATUS" "GET /orgs/{org}/runs (member)"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/orgs/$ORG/submissions" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 200 "$STATUS" "GET /orgs/{org}/submissions (member)"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/orgs/$ORG/runs" -H "$AUTH" -H "X-User-Id: u_nonmember")
check_status 403 "$STATUS" "GET /orgs/{org}/runs non-member → 403"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/orgs/nonexistent-org/runs" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 404 "$STATUS" "GET /orgs/{org}/runs unknown org → 404"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE \
  "$BASE/orgs/?user_id=$USER_ID2&organization=$ORG" -H "$AUTH")
check_status 200 "$STATUS" "DELETE /orgs (remove user 2)"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE \
  "$BASE/orgs/?user_id=$USER_ID2&organization=$ORG" -H "$AUTH")
check_status 404 "$STATUS" "DELETE /orgs already removed → 404"

# ── Cleanup ───────────────────────────────────────────────────────────────────

section "Cleanup"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE "$BASE/submissions/$SUB_ID?user_id=$USER_ID" -H "$AUTH")
check_status 200 "$STATUS" "DELETE /submissions/{id}"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE "$BASE/submissions/$SUB_ID?user_id=$USER_ID" -H "$AUTH")
check_status 409 "$STATUS" "DELETE /submissions/{id} already withdrawn → 409"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" -X DELETE "$BASE/runs/$RUN_ID" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 200 "$STATUS" "DELETE /runs/{id}"

STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/runs/$RUN_ID" -H "$AUTH" -H "X-User-Id: $USER_ID")
check_status 404 "$STATUS" "GET /runs/{id} after delete → 404"

echo
echo "All checks passed."
