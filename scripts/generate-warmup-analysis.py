#!/usr/bin/env python3
"""Evidence for the warm-up cut: how latency changes with a request's position in its run,
where each configuration settles, and what each candidate cut leaves in the statistics the
report publishes. Definitions are in ``data_report/warmup.py``.

Writes ``<output>/warmup-analysis/tables`` and ``.../figures``; reads the database only.

Usage: python3 scripts/generate-warmup-analysis.py --help
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from data_report.database import (
    find_row_ranges,
    has_run_id_index,
    load_runs,
    RowLayoutError,
)
from data_report.pipeline import analyse_all_runs
from data_report.tables import write_csv
from data_report.warmup import (
    bin_ratio_by_rate,
    BIN_STATISTICS,
    cut_rows,
    cut_summary_rows,
    MEASURES,
    position_curve_rows,
    profile_run,
    settling_rows,
    summarise_warmup,
    TOLERANCES,
    WarmupSettings,
)
from data_report.figures import (
    configure_matplotlib,
    plot_warmup_curve,
    plot_warmup_curve_by_rate,
)

MEASURE_LABELS = {"startup": "start-up latency", "response": "response time"}
STATISTIC_LABELS = {"p50": "median", "p99": "99th percentile", "mean": "mean"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--database", type=Path,
                        default=Path(os.environ.get("DB_POST_PROCESSED",
                                                    "db/processed_experiment_data.db")))
    parser.add_argument("--output", type=Path,
                        default=Path(os.environ.get("REPORT_OUTPUT_DIRECTORY", "reports")))
    parser.add_argument("--duration-seconds", type=int,
                        default=int(os.environ.get("DURATION_SECONDS", "50")))
    parser.add_argument("--candidates", type=int, nargs="+", default=[6_300, 10_000, 25_000],
                        help="warm-up cuts under consideration, in requests; marked in the "
                             "figures and flagged in the tables (default: 6300 10000 25000)")
    parser.add_argument("--compare-with", type=int, nargs="*", default=[0, 200, 1_000, 5_000],
                        help="other cuts to tabulate next to the candidates "
                             "(default: 0 200 1000 5000)")
    parser.add_argument("--jobs", type=int, default=min(6, max(1, (os.cpu_count() or 2) - 1)),
                        help="worker processes; each needs ~0.5 GiB for a 2.5 M-row run (default: 6)")
    parser.add_argument("--cache", type=Path, default=None,
                        help="per-run profile cache (default: <output>/warmup-profiles.pkl)")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    parser.add_argument("--limit-runs", type=int, default=None,
                        help="analyse only the first N runs (for trying the script out)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    database: Path = args.database
    if not database.is_file():
        raise SystemExit(f"Database not found: {database}")
    candidates = tuple(sorted(set(args.candidates)))
    if min((*candidates, *args.compare_with)) < 0:
        raise SystemExit("--candidates and --compare-with take request counts, none negative")
    settings = WarmupSettings.build(args.duration_seconds, (*candidates, *args.compare_with))
    output: Path = args.output
    cache: Path = args.cache or output / "warmup-profiles.pkl"
    if args.refresh and cache.exists():
        cache.unlink()

    runs = load_runs(database)
    if args.limit_runs is not None:
        runs = runs[: args.limit_runs]
    if not runs:
        raise SystemExit(f"No runs in {database}")
    print(f"[INFO] {len(runs)} runs in {len({r.config for r in runs})} configurations")
    try:
        row_ranges = None if has_run_id_index(database) else find_row_ranges(database)
        profiles = analyse_all_runs(profile_run, database, runs, settings, cache,
                                    max(1, args.jobs), row_ranges)
    except RowLayoutError as error:
        raise SystemExit(f"[ERROR] {error}") from None
    if not profiles:
        raise SystemExit("No run could be analysed")

    summaries = summarise_warmup(profiles)
    tables = output / "warmup-analysis" / "tables"
    figures = output / "warmup-analysis" / "figures"
    write_csv(tables / "position_curve.csv", position_curve_rows(summaries, settings))
    write_csv(tables / "settling.csv", settling_rows(summaries, settings))
    write_csv(tables / "cuts.csv", cut_rows(summaries, settings, candidates))
    summary = cut_summary_rows(summaries, settings, candidates)
    write_csv(tables / "cuts_summary.csv", summary)

    configure_matplotlib()
    band = max(TOLERANCES)
    marked = ", ".join(f"{c:,}" for c in candidates)
    cores = sorted({s.config.n_cores for s in summaries})
    by_rate = bin_ratio_by_rate(profiles)
    # The compact figure: median and 99th percentile, the mocked latencies pooled.
    rows = [(BIN_STATISTICS.index(key), f"{STATISTIC_LABELS[key]},\n\u00d7 steady level")
            for key in ("p50", "p99")]
    for n_cores in cores:
        suffix = "" if len(cores) == 1 else f"-{n_cores}cores"
        for m, measure in enumerate(MEASURES):
            plot_warmup_curve_by_rate(
                by_rate, settings.edges, m, rows, candidates, band, settings.duration_s,
                figures / f"position_curve_{measure}_by_rate{suffix}.svg", n_cores,
                f"Each run's {MEASURE_LABELS[measure]} over a range of request positions, "
                f"divided by the same run's value over its second half (1\u00d7 = steady); the "
                f"mocked latencies are pooled.\nLine: median over the runs; band around it: "
                f"quartiles. Grey band: within {band:.0%} of steady. Dotted: candidate "
                f"warm-up cuts ({marked} requests).")
            for s, statistic in enumerate(BIN_STATISTICS):
                what = f"{STATISTIC_LABELS[statistic]} {MEASURE_LABELS[measure]}"
                plot_warmup_curve(
                    summaries, settings.edges, m, s, candidates, band, settings.duration_s,
                    figures / f"position_curve_{measure}_{statistic}{suffix}.svg", n_cores,
                    f"{what},\nmultiple of the steady level",
                    f"Each run's {what} over a range of request positions, divided by the same "
                    f"run's value over its second half (1× = steady).\nLine: median over "
                    f"the runs; band around it: quartiles. Grey band: within {band:.0%} of "
                    f"steady. Dotted: candidate warm-up cuts ({marked} requests).")

    print(f"[INFO] Configurations settled within {band:.0%} of the steady level from each cut on "
          f"(of {len(summaries)}):")
    key = f"configs_settled_within_{round(band * 100)}pct"
    for row in summary:
        if (row["grouped_by"], row["measure"]) == ("all", "startup") and row[key] is not None:
            print(f"         start-up {row['statistic']:>4}, cut {row['cut']:>7,}: {row[key]:>3}"
                  f"{'   (candidate)' if row['candidate'] else ''}")
    print(f"[OK] Warm-up analysis written to {output / 'warmup-analysis'}")


if __name__ == "__main__":
    main()
