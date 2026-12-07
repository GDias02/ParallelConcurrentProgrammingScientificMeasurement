#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

usage() {
    cat <<EOF
Usage: $(basename "$0") [setup|experiment|report|all]

Commands:
  setup       Validate the environment and prepare the experiment
  experiment  Run the experiment (pass quick or full after this command);
              full also generates the data report when it finishes
  report      Generate the data report only
  all         Run setup, then the full experiment and its report (default)
EOF
}

run_setup() {
    "$SCRIPT_DIR/scripts/set-up-experiment.bash"
}

run_experiment() {
    "$SCRIPT_DIR/scripts/run-experiment.bash" "$@"
}

run_report() {
    "$SCRIPT_DIR/scripts/generate-data-report.bash"
}

command="${1:-all}"
if [[ $# -gt 0 ]]; then
    shift
fi

case "$command" in
    setup)
        [[ $# -eq 0 ]] || {
            printf 'Error: setup does not accept arguments.\n' >&2
            usage >&2
            exit 2
        }
        run_setup
        ;;
    experiment)
        run_experiment "$@"
        ;;
    report)
        [[ $# -eq 0 ]] || {
            printf 'Error: report does not accept arguments.\n' >&2
            usage >&2
            exit 2
        }
        run_report
        ;;
    all)
        [[ $# -eq 0 ]] || {
            printf 'Error: all does not accept arguments.\n' >&2
            usage >&2
            exit 2
        }
        run_setup
        sleep 1
        echo "Starting the Experiment..."
        sleep 1.5
        run_experiment  # the full experiment generates the report when it finishes
        ;;
    -h|--help)
        [[ $# -eq 0 ]] || {
            printf 'Error: %s does not accept arguments.\n' "$command" >&2
            usage >&2
            exit 2
        }
        usage
        ;;
    *)
        printf 'Error: unknown command: %s\n' "$command" >&2
        usage >&2
        exit 2
        ;;
esac
