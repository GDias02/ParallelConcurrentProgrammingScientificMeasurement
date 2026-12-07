#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ -f "$PROJECT_ROOT/.env" ]]; then
    source "$PROJECT_ROOT/.env"
else
    echo "[ERROR] .env file not found: $PROJECT_ROOT/.env"
    exit 1
fi

DATABASE="${DB_POST_PROCESSED:-./db/processed_experiment_data.db}"
REPORT_SCRIPT="${REPORT_SCRIPT:-./scripts/generate-data-report.py}"
OUTPUT_DIRECTORY="${REPORT_OUTPUT_DIRECTORY:-./reports}"

echo "[INFO] Generating report from $DATABASE"
python3 "$REPORT_SCRIPT" \
    --database "$DATABASE" \
    --output "$OUTPUT_DIRECTORY" \
    --duration-seconds "${DURATION_SECONDS:-50}" \
    --expected-runs "${NUMBER_OF_RUNS:-30}" \
    --warmup-requests "${WARMUP_REQUESTS:-200}"
