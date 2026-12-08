#!/usr/bin/env python3
"""Entry point of the data report: the top-level flow (``main``) and the assembly of one
report variant (``write_variant``). The rest of the code lives in the ``data_report``
package next to this file; start with ``data_report/__init__.py`` for the definitions and
a map of the modules.

Usage: python3 scripts/generate-data-report.py --help
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path

from data_report.cli import parse_args
from data_report.model import AnalysisSettings, RowRange, RunResult
from data_report.metrics import (
    FIGURE_METRICS,
    LATENCY_METRIC_PREFIXES,
    METRIC_BY_KEY,
    MONITOR_METRIC_PREFIXES,
    RESEARCH_QUESTIONS,
    WORKLOAD_FIGURES,
)
from data_report.database import (
    ensure_indexes,
    find_row_ranges,
    has_run_id_index,
    load_runs,
    REQUEST_INDEX,
    RowLayoutError,
)
from data_report.analysis import analyse_run_task
from data_report.pipeline import analyse_all_runs
from data_report.summaries import (
    OverallRank,
    omnibus_tests,
    pairwise_comparisons,
    question_summary,
    rank_groups,
    rank_overall,
    relative_values,
    RankedGroup,
    summarise_variant,
    values_by_group,
)
from data_report.tables import (
    comparison_rows,
    data_quality_rows,
    method_rows,
    omnibus_rows,
    overall_rows,
    question_summary_rows,
    ranking_rows,
    run_rows,
    summary_rows,
    summary_wide_rows,
    write_csv,
)
from data_report.figures import (
    axis_label,
    configure_matplotlib,
    plot_config_metric,
    plot_latency_ecdf,
    plot_methods,
    plot_pairs,
)


def variant_name(warmup: int) -> str:
    return f"warmup-{warmup}req"


def write_variant(results: Sequence[RunResult], warmup: int, output: Path) -> None:
    name = variant_name(warmup)
    tables = output / name / "tables"
    figures = output / name / "figures"
    print(f"[INFO] Writing {name}")

    summaries = summarise_variant(results, warmup)
    write_csv(tables / "runs.csv", run_rows(results, warmup))
    write_csv(tables / "config_summary.csv", summary_rows(summaries))
    write_csv(tables / "config_summary_wide.csv", summary_wide_rows(summaries))
    methods = method_rows(results, warmup)
    write_csv(tables / "methods.csv", methods)

    # The six model + primitive pairs against each other, within each context.
    comparisons = pairwise_comparisons(results, warmup)
    write_csv(tables / "comparisons.csv", comparison_rows(comparisons))
    write_csv(tables / "omnibus_kruskal_wallis.csv", omnibus_rows(omnibus_tests(results, warmup)))
    ranked: list[RankedGroup] = []
    for question in RESEARCH_QUESTIONS:
        ranking = rank_groups(results, warmup, comparisons, question)
        write_csv(tables / f"{question.slug}.csv", ranking_rows(ranking))
        ranked += ranking
    write_csv(tables / "rq_summary.csv",
              question_summary_rows(question_summary(ranked), RESEARCH_QUESTIONS))

    window = (f"first {warmup} requests of each run dropped" if warmup
              else "no warm-up cut, all requests of each run")
    box = "Box: quartiles and median of the per-run values; whiskers: 1.5 IQR; circles: other runs"
    latency_note = f"{box}; {window}."
    throughput_note = f"{box}; all requests of the run."
    monitor_note = f"{box}; whole monitoring recording, JVM start-up included."
    methods_note = (f"Median of the per-run values with its 95% confidence interval "
                    f"(order statistics); {window}.")

    def note_for(key: str) -> str:
        if key.startswith(MONITOR_METRIC_PREFIXES):
            return monitor_note
        return latency_note if key.startswith(LATENCY_METRIC_PREFIXES) else throughput_note

    overall: list[OverallRank] = []
    for n_cores in sorted({c.n_cores for c in summaries}):
        suffix = "" if len({c.n_cores for c in summaries}) == 1 else f"-{n_cores}cores"
        for key in FIGURE_METRICS:
            plot_config_metric(results, warmup, METRIC_BY_KEY[key], figures / f"{key}{suffix}.svg",
                               n_cores, note_for(key))
        ecdf_note = f"Requests pooled over all runs of a configuration; {window}."
        plot_latency_ecdf(results, warmup, "startup", figures / f"ecdf_startup{suffix}.svg",
                          n_cores, ecdf_note)
        plot_latency_ecdf(results, warmup, "response", figures / f"ecdf_response{suffix}.svg",
                          n_cores, ecdf_note)
        # One figure per research question: its headline metric with the answer marked.
        for question in RESEARCH_QUESTIONS:
            headline = question.metrics[0]
            marks = {(e.latency_ms, e.rps, e.group): e.rank == 1 for e in ranked
                     if e.question == question.key and e.metric == headline
                     and e.n_cores == n_cores and e.in_first_group}
            plot_config_metric(
                results, warmup, METRIC_BY_KEY[headline], figures / f"{question.slug}{suffix}.svg",
                n_cores, f"{question.key}. {note_for(headline)}\nTriangles: Mann-Whitney U, "
                f"Holm-adjusted within each rate and latency, alpha = 0.05.",
                (question.first, marks))
            # The main figure of the question: every latency and rate combined.
            overall_ranks = rank_overall(results, warmup, question, n_cores)
            overall += overall_ranks
            answer = {(model, primitive): e.rank == 1
                      for e in overall_ranks if e.metric == headline and e.in_first_group
                      for model, primitive in [e.group.split("/", 1)]}
            scope = (window if headline.startswith(LATENCY_METRIC_PREFIXES)
                     else "whole monitoring recording, JVM start-up included")
            spec = METRIC_BY_KEY[headline]
            plot_pairs(
                relative_values(results, warmup, headline, n_cores),
                f"{spec.label},\nas a multiple of the median for the\nsame latency and target rate",
                figures / f"{question.slug}_overall{suffix}.svg",
                f"{question.key}. Every mocked latency and target rate combined: each run's value "
                f"(measured in {spec.unit}) is divided by the\nmedian of the six pairs at the same "
                f"latency and rate, so 1\u00d7 is typical and 2\u00d7 is twice that; {scope}.\n"
                f"Box: quartiles and median; whiskers: 1.5 IQR; circles: other runs. "
                f"Triangles: Mann-Whitney U, Holm-adjusted, alpha = 0.05.",
                (question.first, answer), reference=1.0)
            # One workload on its own, in the metric's unit.
            for key, latency, rps in WORKLOAD_FIGURES:
                if key != question.key:
                    continue
                groups = values_by_group(results, warmup, headline).get((latency, rps, n_cores), {})
                plot_pairs(
                    {(model, primitive): runs for name, runs in groups.items()
                     for model, primitive in [name.split("/", 1)]},
                    axis_label(METRIC_BY_KEY[headline]),
                    figures / f"{question.slug}_{latency}ms_{rps}rps{suffix}.svg",
                    f"{question.key}. Mocked latency {latency} ms, target rate {rps:,} req/s: one "
                    f"value per run; {scope}.\nBox: quartiles and median; whiskers: 1.5 IQR; "
                    f"circles: other runs. Triangles: Mann-Whitney U, Holm-adjusted, alpha = 0.05.",
                    (question.first, {(model, primitive): first
                                      for (lat, rate, name), first in marks.items()
                                      if (lat, rate) == (latency, rps)
                                      for model, primitive in [name.split("/", 1)]}))
        for statistic in ("p50", "p99"):
            plot_methods(methods, figures / f"methods_response_{statistic}{suffix}.svg", n_cores,
                         methods_note, statistic)
    write_csv(tables / "rq_overall.csv", overall_rows(overall))


def main() -> None:
    args = parse_args()
    database: Path = args.database
    if not database.is_file():
        raise SystemExit(f"Database not found: {database}")
    warmups = tuple(sorted(set(args.warmup_requests)))
    if not warmups or warmups[0] < 0:
        raise SystemExit("--warmup-requests needs at least one value, none negative")
    settings = AnalysisSettings(args.duration_seconds, warmups, args.local_timezone)
    output: Path = args.output
    cache: Path = args.cache or output / "run-results.pkl"
    if args.refresh and cache.exists():
        cache.unlink()

    configure_matplotlib()
    ensure_indexes(database, create=not args.no_create_index)
    if args.create_index and not args.no_create_index:
        ensure_indexes(database, create=True, indexes=(REQUEST_INDEX,))
    row_ranges: dict[int, RowRange] | None = None
    if has_run_id_index(database):
        print("[INFO] Reading requests through the existing run_id index")
    else:
        started = time.monotonic()
        try:
            row_ranges = find_row_ranges(database)
        except RowLayoutError as error:
            raise SystemExit(f"[ERROR] {error}") from None
        print(f"[INFO] Located {len(row_ranges)} runs' rowid blocks in "
              f"{time.monotonic() - started:.1f}s")
    runs = load_runs(database)
    if args.limit_runs is not None:
        runs = runs[: args.limit_runs]
    if not runs:
        raise SystemExit(f"No runs in {database}")
    print(f"[INFO] {len(runs)} runs in {len({r.config for r in runs})} configurations")

    if row_ranges is not None:
        missing = [run.run_id for run in runs if run.run_id not in row_ranges]
        if missing:
            print(f"[WARNING] {len(missing)} runs have no request rows: {missing[:5]}...")
    try:
        results = analyse_all_runs(analyse_run_task, database, runs, settings, cache,
                                   max(1, args.jobs), row_ranges)
    except RowLayoutError as error:
        raise SystemExit(f"[ERROR] {error}") from None
    if not results:
        raise SystemExit("No run could be analysed")

    quality = data_quality_rows(results, args.expected_runs, warmups[0])
    write_csv(output / "data_quality.csv", quality)
    short = sorted({str(r["experiment"]) + f" {r['latency_ms']}ms {r['rps']}rps"
                    for r in quality if r["runs_in_config"] != args.expected_runs})
    for line in short:
        print(f"[WARNING] Not {args.expected_runs} runs: {line}")
    relative = sum(1 for result in results if result.alignment == "relative")
    if relative:
        print(f"[INFO] {relative}/{len(results)} runs have a monotonic runs.start_time "
              f"(System.nanoTime): power and memory are timed from the first monitoring "
              f"sample and cover the whole recording, JVM start-up included")
    flagged = sum(1 for r in quality if r["warnings"])
    if flagged:
        print(f"[WARNING] {flagged} runs have warnings; see {output / 'data_quality.csv'}")

    for warmup in warmups:
        write_variant(results, warmup, output)
    print(f"[OK] Report written to {output}")


if __name__ == "__main__":
    main()
