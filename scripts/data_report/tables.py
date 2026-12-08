"""Turn results, summaries and comparisons into CSV rows and write them.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from .model import ConfigKey, MethodStats, RunResult, Summaries
from .metrics import METRIC_BY_KEY, METRICS, ResearchQuestion
from .summaries import (
    ALPHA,
    Comparison,
    Omnibus,
    OverallRank,
    QuestionSummary,
    RankedGroup,
    summarise,
    vargha_delaney_magnitude,
)

def context_columns(entry: Comparison | Omnibus | RankedGroup) -> dict[str, object]:
    return {"latency_ms": entry.latency_ms, "rps": entry.rps, "n_cores": entry.n_cores}


def comparison_rows(comparisons: Sequence[Comparison]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for comparison in comparisons:
        metric = METRIC_BY_KEY[comparison.metric]
        rows.append(context_columns(comparison) | {
            "metric": comparison.metric,
            "unit": metric.unit,
            "better": metric.better,
            "group_a": comparison.group_a,
            "group_b": comparison.group_b,
            "n_a": comparison.n_a,
            "n_b": comparison.n_b,
            "median_a": comparison.median_a,
            "median_b": comparison.median_b,
            "relative_difference_b_vs_a": comparison.relative_difference,
            "mann_whitney_u": comparison.u_statistic,
            "p_value": comparison.p_value,
            "p_holm": comparison.p_holm,
            "significant_0.05": comparison.p_holm < ALPHA,
            "a12_p_a_greater_b": comparison.a12,
            "effect_magnitude": vargha_delaney_magnitude(comparison.a12),
        })
    return rows


def omnibus_rows(tests: Sequence[Omnibus]) -> list[dict[str, object]]:
    return [context_columns(test) | {
        "metric": test.metric,
        "n_groups": test.n_groups,
        "n_runs": test.n_runs,
        "kruskal_wallis_h": test.h_statistic,
        "p_value": test.p_value,
        "p_holm": test.p_holm,
        "significant_0.05": test.p_holm < ALPHA,
    } for test in tests]


def ranking_rows(ranked: Sequence[RankedGroup]) -> list[dict[str, object]]:
    """One row per pair, context and metric; rank 1 answers the research question."""
    return [{"question": entry.question} | context_columns(entry) | {
        "metric": entry.metric,
        "unit": METRIC_BY_KEY[entry.metric].unit,
        "rank": entry.rank,
        "pair": entry.group,
        "n_runs": entry.stats.n,
        "median": entry.stats.median,
        "q1": entry.stats.q1,
        "q3": entry.stats.q3,
        "median_ci95_low": entry.stats.median_ci95_low,
        "median_ci95_high": entry.stats.median_ci95_high,
        "relative_to_first": entry.relative_to_first,
        "p_holm_vs_first": entry.p_holm_vs_first,
        "a12_p_greater_than_first": entry.a12_vs_first,
        "in_first_group": entry.in_first_group,
        "not_different_from": "; ".join(entry.not_different_from),
    } for entry in ranked]


def overall_rows(ranked: Sequence[OverallRank]) -> list[dict[str, object]]:
    """Pairs ranked over all mocked latencies and target rates; values are relative (x)."""
    return [{
        "question": entry.question,
        "n_cores": entry.n_cores,
        "metric": entry.metric,
        "rank": entry.rank,
        "pair": entry.group,
        "n_runs": entry.stats.n,
        "relative_median": entry.stats.median,
        "relative_q1": entry.stats.q1,
        "relative_q3": entry.stats.q3,
        "relative_median_ci95_low": entry.stats.median_ci95_low,
        "relative_median_ci95_high": entry.stats.median_ci95_high,
        "p_holm_vs_first": entry.p_holm_vs_first,
        "a12_p_greater_than_first": entry.a12_vs_first,
        "in_first_group": entry.in_first_group,
        "not_different_from": "; ".join(entry.not_different_from),
    } for entry in ranked]


def question_summary_rows(
    summary: Sequence[QuestionSummary], questions: Sequence[ResearchQuestion],
) -> list[dict[str, object]]:
    by_key = {question.key: question for question in questions}
    return [{
        "question": entry.question,
        "text": by_key[entry.question].text,
        "first_is": by_key[entry.question].first,
        "metric": entry.metric,
        "pair": entry.group,
        "contexts": entry.contexts,
        "times_first": entry.times_first,
        "times_in_first_group": entry.times_in_first_group,
        "mean_rank": entry.mean_rank,
    } for entry in summary]


def format_value(value: object) -> object:
    if isinstance(value, float):
        return "" if not math.isfinite(value) else f"{value:.6g}"
    return value


def write_csv(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: format_value(value) for key, value in row.items()})


def config_columns(config: ConfigKey) -> dict[str, object]:
    return {
        "experiment": config.experiment,
        "model": config.model,
        "primitive": config.primitive,
        "latency_ms": config.latency_ms,
        "rps": config.rps,
        "n_cores": config.n_cores,
    }


def run_rows(results: Sequence[RunResult], warmup: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for result in sorted(results, key=lambda r: (r.run.config, r.run.start_time_ns)):
        row: dict[str, object] = {"run_id": result.run.run_id} | config_columns(result.run.config)
        row |= {metric.key: result.variants[warmup].scalars[metric.key] for metric in METRICS}
        rows.append(row)
    return rows


def summary_rows(summaries: Summaries) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for config, by_metric in summaries.items():
        for metric in METRICS:
            s = by_metric[metric.key]
            rows.append(config_columns(config) | {
                "metric": metric.key, "unit": metric.unit, "n_runs": s.n, "median": s.median,
                "q1": s.q1, "q3": s.q3, "median_ci95_low": s.median_ci95_low,
                "median_ci95_high": s.median_ci95_high, "mean": s.mean, "std": s.std,
                "min": s.minimum, "max": s.maximum,
            })
    return rows


def summary_wide_rows(summaries: Summaries) -> list[dict[str, object]]:
    """One row per configuration: mean and median of each metric, easy to pivot in LaTeX."""
    rows: list[dict[str, object]] = []
    for config, by_metric in summaries.items():
        row = config_columns(config)
        row["n_runs"] = max((s.n for s in by_metric.values()), default=0)
        for metric in METRICS:
            row[f"{metric.key}_mean"] = by_metric[metric.key].mean
            row[f"{metric.key}_median"] = by_metric[metric.key].median
        rows.append(row)
    return rows


def method_rows(results: Sequence[RunResult], warmup: int) -> list[dict[str, object]]:
    grouped: dict[tuple[ConfigKey, str], list[MethodStats]] = defaultdict(list)
    for result in results:
        for method, method_stats in result.variants[warmup].methods.items():
            grouped[(result.run.config, method)].append(method_stats)
    rows: list[dict[str, object]] = []
    for (config, method), members in sorted(grouped.items()):
        p50 = summarise([m.response_p50_ms for m in members])
        p99 = summarise([m.response_p99_ms for m in members])
        rows.append(config_columns(config) | {
            "method": method, "n_runs": p50.n, "requests_total": sum(m.count for m in members),
            "response_p50_ms_median": p50.median,
            "response_p50_ms_median_ci95_low": p50.median_ci95_low,
            "response_p50_ms_median_ci95_high": p50.median_ci95_high,
            "response_p50_ms_mean": p50.mean,
            "response_p99_ms_median": p99.median,
            "response_p99_ms_median_ci95_low": p99.median_ci95_low,
            "response_p99_ms_median_ci95_high": p99.median_ci95_high,
            "response_p99_ms_mean": p99.mean,
        })
    return rows


def data_quality_rows(
    results: Sequence[RunResult], expected_runs: int, warmup: int
) -> list[dict[str, object]]:
    counts: dict[ConfigKey, int] = defaultdict(int)
    for result in results:
        counts[result.run.config] += 1
    rows: list[dict[str, object]] = []
    for result in sorted(results, key=lambda r: (r.run.config, r.run.start_time_ns)):
        scalars = result.variants[warmup].scalars
        rows.append({"run_id": result.run.run_id} | config_columns(result.run.config) | {
            "runs_in_config": counts[result.run.config],
            "expected_runs": expected_runs,
            "alignment": result.alignment,
            "recorded_requests": scalars["scheduled_requests"],
            "warmup_requests_dropped": min(float(warmup), scalars["scheduled_requests"]),
            "scheduled_ratio": scalars["scheduled_ratio"],
            "process_power_samples": scalars["process_power_samples"],
            "process_power_invalid_samples": scalars["process_power_invalid_samples"],
            "memory_samples": scalars["memory_samples"],
            "warnings": "; ".join(result.warnings),
        })
    return rows
