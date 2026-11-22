#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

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

if [[ -f "$PROJECT_ROOT/.env" ]]; then
    source "$PROJECT_ROOT/.env"
else
    error ".env file not found: $PROJECT_ROOT/.env"
    exit 1
fi

DATABASE="${DATABASE:-./db/scientificmeasurement.db}"
PROCESSED_DATABASE="${DB_POST_PROCESSED:-./db/processed_experiment_data.db}"
BACKUP_DATABASE="${DB_BACKUP:-./db/backup.db}"
POST_PROCESSING="${POST_PROCESSING:-./scripts/post_experiment_data_processing.py}"
export DATABASE
export POST_PROCESSING
export DURATION_SECONDS
export NUMBER_OF_RUNS
export HEAP_MB
export SEED

# Predefined experiment values
# Add or remove values from these arrays to change the run matrix.
read -r -a EXPERIMENT_NAMES <<< "${EXPERIMENT_NAMES:-}"
read -r -a LATENCY_VALUES_MS <<< "${LATENCY_VALUES_MS:-}"
read -r -a RPS_VALUES <<< "${RPS_VALUES:-}"
read -r -a CPU_CORE_VALUES <<< "${CPU_CORE_VALUES:-}"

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
        --source-database "$DATABASE" \
        --output-database "$PROCESSED_DATABASE" \
        --duration-seconds "$DURATION_SECONDS"
}

backup_processed_database() {
    info "Backing up processed experiment data"
    cp "$PROCESSED_DATABASE" "$BACKUP_DATABASE"
    success "Processed database backed up to $BACKUP_DATABASE"
}

# ============================
# Core experiment execution
# ============================

monitor_memory_consumption() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local iter="$5"
    local pid_file="benchmark.pid"

    # Wait for the app to write its PID (it may not exist yet)
    while [ ! -s "$pid_file" ]; do
        sleep 0.1
    done

    local pid
    pid="$(cat "$pid_file")"

    output_file="db/memory-consumption-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv"
    echo "hora,rss_kb" > "$output_file"
    
    while kill -0 "$pid" 2>/dev/null; do
        echo "$(date +%H:%M:%S),$(ps -o rss= -p "$pid")" >> "$output_file"
        sleep 0.5
    done
}

monitor_power() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local iter="$5"
    local pid_file="benchmark.pid"

    # Wait for the app to write its PID (it may not exist yet)
    while [ ! -s "$pid_file" ]; do
        sleep 0.1
    done

    local pid
    pid="$(cat "$pid_file")"

    exec sudo powerjoular -p "$pid" \
        -f "db/power-metrics-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv"
}

run_experiment_once() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local seed="$5"
    local cpu_cores="$6"
    local heap_mb="$7"
    local iter="$8"
    local power_pid=""

    if [[ "$iter" != "-1" ]]; then
        reset_database

        monitor_power "$experiment_name" "$latency_ms" "$rps" "$duration_seconds" "$iter" &
        power_pid=$!

        monitor_memory_consumption "$experiment_name" "$latency_ms" "$rps" "$duration_seconds" "$iter" &
        memory_pid=$!
    fi

    info "Running ${CYAN}$experiment_name${RESET} (latency=${latency_ms}ms rps=$rps duration=${duration_seconds}s seed=$seed cores=$cpu_cores)"
    ./gradlew --no-daemon \
        -PbenchCpus="$cpu_cores" \
        -PbenchHeapMb="$heap_mb" \
        :experiment-runner:runExperiment \
        --args="$experiment_name $latency_ms $rps $duration_seconds $seed"

    if [[ -n "$power_pid" ]]; then
        sudo kill -INT "$power_pid" 2>/dev/null
        wait "$power_pid" 2>/dev/null

        sudo kill -INT "$memory_pid" 2>/dev/null
        wait "$memory_pid" 2>/dev/null

        process_experiment_data
    fi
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
                            "$DURATION_SECONDS" "$SEED" "$cpu_cores" "$HEAP_MB" "$run_number"
                    done
                done
            done
        done
    done
}

# ============================
# Quick experiment test
# ============================

run_quick_test() {
    local duration_seconds=5
    local latency_ms="${LATENCY_VALUES_MS[0]}"
    local rps="${RPS_VALUES[0]}"
    local cpu_cores="${CPU_CORE_VALUES[0]}"

    export DURATION_SECONDS="$duration_seconds"

    for experiment_name in "${EXPERIMENT_NAMES[@]}"; do
        info "Quick test: ${CYAN}$experiment_name${RESET} (10 seconds)"
        run_experiment_once \
            "$experiment_name" "$latency_ms" "$rps" \
            "$duration_seconds" "$SEED" "$cpu_cores" "$HEAP_MB" -1
    done
}

# ============================
# Entry point
# ============================

case "${1:-full}" in
    quick|test)
        run_quick_test
        ;;
    full)
        run_experiment_matrix
        backup_processed_database
        ;;
    *)
        error "Usage: $0 {full|quick}"
        exit 1
        ;;
esac