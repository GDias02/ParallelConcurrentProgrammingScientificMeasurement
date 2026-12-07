#!/bin/bash

set -euo pipefail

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

if [[ -f ".env" ]]; then
    source ".env"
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

PID_FILE="benchmark.pid"
POWER_MONITOR_PID=""
MEMORY_MONITOR_PID=""

stop_monitors() {
    local status=0

    if [[ -n "$POWER_MONITOR_PID" ]]; then
        sudo kill -INT "$POWER_MONITOR_PID" 2>/dev/null || true
        wait "$POWER_MONITOR_PID" 2>/dev/null || status=$?
        POWER_MONITOR_PID=""
    fi

    if [[ -n "$MEMORY_MONITOR_PID" ]]; then
        kill -INT "$MEMORY_MONITOR_PID" 2>/dev/null || true
        wait "$MEMORY_MONITOR_PID" 2>/dev/null || status=$?
        MEMORY_MONITOR_PID=""
    fi

    : > "$PID_FILE" 2>/dev/null || true
    return 0
}

cleanup_on_exit() {
    stop_monitors
}

trap cleanup_on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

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

backup_processed_database() {
    info "Backing up processed experiment data"
    cp "$PROCESSED_DATABASE" "$BACKUP_DATABASE"
    success "Processed database backed up to $BACKUP_DATABASE"
}

generate_report() {
    info "Generating the data report"
    "$(dirname -- "${BASH_SOURCE[0]}")/generate-data-report.bash"
    success "Data report generated"
}

# ============================
# Core experiment execution
# ============================

wait_for_pid() {
    local timeout_seconds="${1:-30}"
    local elapsed=0

    while (( elapsed < timeout_seconds * 10 )); do
        if [[ -s "$PID_FILE" ]]; then
            local pid
            pid="$(tr -d '[:space:]' < "$PID_FILE")"
            if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
                printf '%s' "$pid"
                return 0
            fi
        fi
        sleep 0.1
        ((elapsed++))
    done

    error "Timed out waiting for the experiment PID in $PID_FILE"
    return 1
}

monitor_memory_consumption() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local iter="$5"
    local pid

    pid="$(wait_for_pid)" || exit 1

    local output_file="db/memory-consumption-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv"
    echo "hora,rss_kb" > "$output_file"

    while kill -0 "$pid" 2>/dev/null; do
        local rss
        rss="$(ps -o rss= -p "$pid" 2>/dev/null | tr -d ' ' || true)"
        [[ -n "$rss" ]] && echo "$(date +%H:%M:%S),$rss" >> "$output_file"
        sleep 0.5
    done
}

monitor_power() {
    local experiment_name="$1"
    local latency_ms="$2"
    local rps="$3"
    local duration_seconds="$4"
    local iter="$5"
    local pid

    pid="$(wait_for_pid)" || exit 1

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

    if [[ "$iter" != "-1" ]]; then
        reset_database

        : > "$PID_FILE"
        # Remove leftovers from a previous attempt of this same iteration, including
        # powerjoular's per-process file (power-metrics-...-<iter>-<PID>.csv).
        rm -f \
            "db/power-metrics-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv" \
            "db/power-metrics-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}-"[0-9]*.csv \
            "db/memory-consumption-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv"

        monitor_power "$experiment_name" "$latency_ms" "$rps" "$duration_seconds" "$iter" &
        POWER_MONITOR_PID=$!

        monitor_memory_consumption "$experiment_name" "$latency_ms" "$rps" "$duration_seconds" "$iter" &
        MEMORY_MONITOR_PID=$!
    fi

    info "Running ${CYAN}$experiment_name${RESET} (latency=${latency_ms}ms rps=$rps duration=${duration_seconds}s seed=$seed cores=$cpu_cores)"
    local exit_code=0
    ./gradlew --no-daemon \
        -PbenchCpus="$cpu_cores" \
        -PbenchHeapMb="$heap_mb" \
        :experiment-runner:runExperiment \
        --args="$experiment_name $latency_ms $rps $duration_seconds $seed" \
        || exit_code=$?

    if (( exit_code != 0 )); then
        warning "Experiment failed/timed out (exit=$exit_code): $experiment_name latency=$latency_ms rps=$rps cores=$cpu_cores iter=$iter"
        echo "$(date -Iseconds),$experiment_name,$latency_ms,$rps,$duration_seconds,$cpu_cores,$iter,$exit_code" >> "${FAILED_RUNS_LOG:-db/failed-runs.csv}"
        if [[ "$iter" != "-1" ]]; then
            stop_monitors
        fi
        touch $PID_FILE
        rm -f $PID_FILE
        touch $PID_FILE
        return 0
    fi

    if [[ "$iter" != "-1" ]]; then
        stop_monitors

        # The script derives the per-process file (…-<iter>-<PID>.csv) from this base name,
        # and deletes all three CSVs only after every insert has been committed.
        local post_exit_code=0
        python3 "$POST_PROCESSING" \
            --source-database "$DATABASE" \
            --output-database "$PROCESSED_DATABASE" \
            --duration-seconds "$DURATION_SECONDS" \
            --power-metrics-file "db/power-metrics-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv" \
            --memory-metrics-file "db/memory-consumption-${experiment_name}-${latency_ms}-${rps}-${duration_seconds}-${iter}.csv" \
            || post_exit_code=$?

        if (( post_exit_code != 0 )); then
            warning "Post-processing failed (exit=$post_exit_code): $experiment_name latency=$latency_ms rps=$rps cores=$cpu_cores iter=$iter"
            echo "$(date -Iseconds),$experiment_name,$latency_ms,$rps,$duration_seconds,$cpu_cores,$iter,post-processing:$post_exit_code" >> "${FAILED_RUNS_LOG:-db/failed-runs.csv}"
        fi
    fi
}

# ============================
# Experiment matrix
# ============================

run_experiment_matrix() {
    # local skipped=0
    for experiment_name in "${EXPERIMENT_NAMES[@]}"; do
        for latency_ms in "${LATENCY_VALUES_MS[@]}"; do
            for rps in "${RPS_VALUES[@]}"; do
                for cpu_cores in "${CPU_CORE_VALUES[@]}"; do
                    # if [[ "$skipped" -eq 0 &&  
                    #       "$experiment_name" == "fork-join-virtual-threads" &&
                    #       "$latency_ms" == "10" &&
                    #       "$rps" == "1000"
                    #       ]]; then
                    #     skipped=1
                    # fi
                    # # Skip already measured experiments
                    # if [[ "$skipped" -eq 0 &&  
                    #       ("$experiment_name" == "fork-join-threads" ||
                    #         "$experiment_name" == "fork-join-virtual-threads"
                    #       ) ]]; then
                    #     info "Skipping already measured combination"
                    #     continue
                    # fi
                    # if [[
                    #     "$experiment_name" != "fork-join-coroutines"
                    # ]]; then
                    #     info "Skipping already measured combination"
                    #     continue
                    # fi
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
    local duration_seconds=2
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
        generate_report
        ;;
    *)
        error "Usage: $0 {full|quick}"
        exit 1
        ;;
esac
