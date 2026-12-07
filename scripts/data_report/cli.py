"""Statistical analysis and SVG figures for the JVM concurrency load-tester experiment.

Command line arguments of ``generate-data-report.py``. See the package docstring in
``__init__.py`` for the definitions.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--database", type=Path,
                        default=Path(os.environ.get("DB_POST_PROCESSED",
                                                    "db/processed_experiment_data.db")))
    parser.add_argument("--output", type=Path, default=Path("report"))
    parser.add_argument("--duration-seconds", type=int,
                        default=int(os.environ.get("DURATION_SECONDS", "50")))
    parser.add_argument("--warmup-requests", type=int, nargs="*", default=[200],
                        help="warm-up cuts to report: the first N requests of each run are left "
                             "out of the latency metrics; each greater than zero (default: 200)")
    parser.add_argument("--expected-runs", type=int,
                        default=int(os.environ.get("NUMBER_OF_RUNS", "30")))
    parser.add_argument("--local-timezone", default="Europe/Lisbon",
                        help="timezone of the memory sampler's HH:MM:SS timestamps")
    parser.add_argument("--jobs", type=int, default=min(6, max(1, (os.cpu_count() or 2) - 1)),
                        help="worker processes; each needs ~0.5 GiB for a 2.5 M-row run (default: 6)")
    parser.add_argument("--cache", type=Path, default=None,
                        help="per-run result cache (default: <output>/run-results.pkl)")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    parser.add_argument("--no-create-index", action="store_true",
                        help="never write to the database (skips the small-table indexes)")
    parser.add_argument("--create-index", action="store_true",
                        help="build an index on request_response_metrics(run_id) instead of "
                             "reading rowid blocks; full sort, ~30-50 GB, normally not needed")
    parser.add_argument("--limit-runs", type=int, default=None,
                        help="analyse only the first N runs (for trying the script out)")
    return parser.parse_args()
