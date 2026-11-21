#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

DATABASE="./db/scientificmeasurement.db"
POST_PROCESSING="./scripts/post_experiment_data_processing.py"

# Terminal colors
BLUE='\033[1;34m'
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
RED='\033[1;31m'
CYAN='\033[1;36m'
RESET='\033[0m'

info() {
    printf "${BLUE}[INFO]${RESET} %b\n" "$1"
}

success() {
    printf "${GREEN}[OK]${RESET} %b\n" "$1"
}

warning() {
    printf "${YELLOW}[WARNING]${RESET} %b\n" "$1"
}

error() {
    printf "${RED}[ERROR]${RESET} %b\n" "$1" >&2
}

# Predefined experiment values
# Add or remove values from these arrays to change the run matrix.
EXPERIMENT_NAMES=(
    "fork-join-threads"
    "fork-join-virtual-threads"
    "fork-join-coroutines"
    "master-worker-threads"
    "master-worker-virtual-threads"
    "master-worker-coroutines"
)
LATENCY_VALUES_MS=(
    0
    10
    50
)
RPS_VALUES=(
    100
    1000
    10000
    50000
)
CPU_CORE_VALUES=(
    1
    2
    4
    8
)
# Quality of life, not meant to cycle through them:
NUMBER_OF_RUNS=30
HEAP_MB=4096 # Only 4GB max
DURATION_SECONDS=50
SEED=57163

# ============================
# Database preparation
# ============================

reset_database() {
    info "Resetting $DATABASE"
    rm -f "$DATABASE"

    ./gradlew :db:initializeSchema
    success "Database is ready"
}

# ============================
# Post-experiment processing
# ============================

process_experiment_data() {
    info "Running post-experiment data processing"
    python3 "$POST_PROCESSING" \
        --source-database "$DATABASE"
}

# ============================
# Core experiment execution
# ============================

run_experiment_once() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local seed="$5"
    local cpu_cores="$6"
    local heap_mb="$7"

    reset_database

    info "Running ${CYAN}$experiment_name${RESET} (latency=${latency_ms}ms rps=$rps duration=${duration_seconds}s seed=$seed cores=$cpu_cores)"
    ./gradlew --no-daemon \
        -PbenchCpus="$cpu_cores" \
        -PbenchHeapMb="$heap_mb" \
        :experiment-runner:runExperiment \
        --args="$experiment_name $latency_ms $rps $duration_seconds $seed"

    process_experiment_data
}

# ============================
# Experiment matrix
# ============================

run_experiment_matrix() {
    for experiment_name in "${EXPERIMENT_NAMES[@]}"; do
        for latency_ms in "${LATENCY_VALUES_MS[@]}"; do
            for rps in "${RPS_VALUES[@]}"; do
                for cpu_cores in "${CPU_CORE_VALUES[@]}"; do
                    for ((run_number = 1; run_number <= NUMBER_OF_RUNS; run_number++)); do
                        info "Run ${CYAN}$run_number${RESET}/${NUMBER_OF_RUNS}"
                        run_experiment_once \
                            "$experiment_name" "$latency_ms" "$rps" \
                            "$DURATION_SECONDS" "$SEED" "$cpu_cores" "$HEAP_MB"
                    done
                done
            done
        done
    done
}

# ============================
# Entry point
# ============================

run_experiment_matrix