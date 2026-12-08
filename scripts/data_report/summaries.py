"""Statistics across the runs of a configuration, none of which assumes a distribution.

Per configuration and metric: median, quartiles and a distribution-free confidence
interval of the median. Per context (mocked latency, target rate, cores) and metric, the
six model + primitive pairs are compared with a Kruskal-Wallis test, then with
Mann-Whitney U on every pairing (Holm-adjusted, Vargha-Delaney A12 as the effect size),
and ranked by median to answer the research questions. The same ranking is also made over
all contexts at once, on values relative to each context's typical value.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TypeAlias

import numpy as np
from scipy import stats

from .model import ConfigKey, F64Array, MODELS, PRIMITIVES, RunResult, Summaries, SummaryStats
from .metrics import METRICS, ResearchQuestion

ALPHA = 0.05
Context: TypeAlias = tuple[int, int, int]  # mocked latency (ms), target rate (req/s), cores


def median_interval(ordered: F64Array) -> tuple[float, float]:
    """95% confidence interval of the median from order statistics (binomial ranks).

    Exact and distribution-free; its coverage is at least 95%. For 30 runs it spans the
    10th to the 21st smallest value. Below 6 runs no such interval exists.
    """
    n = int(ordered.size)
    rank = int(stats.binom.ppf(0.025, n, 0.5)) if n else 0
    if rank < 1:
        return math.nan, math.nan
    return float(ordered[rank - 1]), float(ordered[n - rank])


def summarise(values: Sequence[float]) -> SummaryStats:
    array = np.sort(np.asarray([v for v in values if math.isfinite(v)], dtype=np.float64))
    n = int(array.size)
    if n == 0:
        nan = math.nan
        return SummaryStats(0, nan, nan, nan, nan, nan, nan, nan, nan, nan)
    q1, median, q3 = (float(q) for q in np.percentile(array, (25.0, 50.0, 75.0)))
    low, high = median_interval(array)
    return SummaryStats(n, float(array.mean()), float(array.std(ddof=1)) if n > 1 else math.nan,
                        median, q1, q3, low, high, float(array[0]), float(array[-1]))


def summarise_variant(results: Sequence[RunResult], warmup: int) -> Summaries:
    grouped: dict[ConfigKey, list[RunResult]] = defaultdict(list)
    for result in results:
        grouped[result.run.config].append(result)
    return {
        config: {
            metric.key: summarise([r.variants[warmup].scalars[metric.key] for r in members])
            for metric in METRICS
        }
        for config, members in sorted(grouped.items())
    }


def vargha_delaney_magnitude(a12: float) -> str:
    distance = abs(a12 - 0.5)
    if distance < 0.06:
        return "negligible"
    if distance < 0.14:
        return "small"
    if distance < 0.21:
        return "medium"
    return "large"


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    indexed = sorted((p, i) for i, p in enumerate(p_values) if math.isfinite(p))
    adjusted = [math.nan] * len(p_values)
    running_max = 0.0
    m = len(indexed)
    for rank, (p, i) in enumerate(indexed):
        running_max = max(running_max, min(1.0, (m - rank) * p))
        adjusted[i] = running_max
    return adjusted


def group_name(config: ConfigKey) -> str:
    return f"{config.model}/{config.primitive}"


def group_order(config: ConfigKey) -> tuple[int, int, str, str]:
    model = MODELS.index(config.model) if config.model in MODELS else len(MODELS)
    primitive = (PRIMITIVES.index(config.primitive) if config.primitive in PRIMITIVES
                 else len(PRIMITIVES))
    return model, primitive, config.model, config.primitive


def values_by_group(
    results: Sequence[RunResult], warmup: int, metric: str,
) -> dict[Context, dict[str, F64Array]]:
    """Finite per-run values of a metric: context -> model/primitive pair -> values."""
    collected: dict[ConfigKey, list[float]] = defaultdict(list)
    for result in results:
        value = result.variants[warmup].scalars[metric]
        if math.isfinite(value):
            collected[result.run.config].append(value)
    grouped: dict[Context, dict[str, F64Array]] = defaultdict(dict)
    for config in sorted(collected, key=lambda c: (c.latency_ms, c.rps, c.n_cores, group_order(c))):
        grouped[(config.latency_ms, config.rps, config.n_cores)][group_name(config)] = (
            np.asarray(collected[config], dtype=np.float64))
    return dict(grouped)


def compared_metrics() -> list[str]:
    compared = [metric.key for metric in METRICS if metric.compare]
    if "achieved_rps" not in compared:
        compared.append("achieved_rps")
    return compared


@dataclass(frozen=True, slots=True)
class Comparison:
    latency_ms: int
    rps: int
    n_cores: int
    metric: str
    group_a: str
    group_b: str
    n_a: int
    n_b: int
    median_a: float
    median_b: float
    relative_difference: float  # (median_b - median_a) / median_a
    u_statistic: float
    p_value: float
    a12: float  # P(value_a > value_b) + 0.5 P(tie)
    p_holm: float = math.nan  # Holm over the pairings of one context and metric


def mann_whitney(a: F64Array, b: F64Array) -> tuple[float, float]:
    """Two-sided Mann-Whitney U statistic of ``a`` and its p-value."""
    if np.all(a == a[0]) and np.all(b == a[0]):
        return a.size * b.size / 2.0, 1.0
    test = stats.mannwhitneyu(a, b, alternative="two-sided", method="auto")
    return float(test.statistic), float(test.pvalue)


def compare_samples(
    context: Context, metric: str, group_a: str, group_b: str, a: F64Array, b: F64Array,
) -> Comparison | None:
    if a.size < 3 or b.size < 3:
        return None
    median_a, median_b = float(np.median(a)), float(np.median(b))
    u, p = mann_whitney(a, b)
    relative = (median_b - median_a) / median_a if median_a != 0 else math.nan
    return Comparison(*context, metric, group_a, group_b, int(a.size), int(b.size),
                      median_a, median_b, relative, u, p, u / (a.size * b.size))


def pairwise_comparisons(results: Sequence[RunResult], warmup: int) -> list[Comparison]:
    """Every pairing of the model + primitive pairs, within each context and metric."""
    comparisons: list[Comparison] = []
    for metric in compared_metrics():
        for context, groups in values_by_group(results, warmup, metric).items():
            names = list(groups)
            family = [
                comparison
                for i, name_a in enumerate(names) for name_b in names[i + 1:]
                if (comparison := compare_samples(context, metric, name_a, name_b,
                                                  groups[name_a], groups[name_b]))
            ]
            adjusted = holm_adjust([c.p_value for c in family])
            comparisons += [replace(c, p_holm=p) for c, p in zip(family, adjusted, strict=True)]
    return comparisons


@dataclass(frozen=True, slots=True)
class Omnibus:
    latency_ms: int
    rps: int
    n_cores: int
    metric: str
    n_groups: int
    n_runs: int
    h_statistic: float
    p_value: float
    p_holm: float = math.nan  # Holm over the contexts of one metric


def omnibus_tests(results: Sequence[RunResult], warmup: int) -> list[Omnibus]:
    """Kruskal-Wallis: do the model + primitive pairs of a context differ at all?"""
    tests: list[Omnibus] = []
    for metric in compared_metrics():
        family: list[Omnibus] = []
        for context, groups in values_by_group(results, warmup, metric).items():
            samples = [values for values in groups.values() if values.size >= 3]
            if len(samples) < 2:
                continue
            pooled = np.concatenate(samples)
            if np.all(pooled == pooled[0]):
                h, p = 0.0, 1.0
            else:
                test = stats.kruskal(*samples)
                h, p = float(test.statistic), float(test.pvalue)
            family.append(Omnibus(*context, metric, len(samples), int(pooled.size), h, p))
        adjusted = holm_adjust([t.p_value for t in family])
        tests += [replace(t, p_holm=p) for t, p in zip(family, adjusted, strict=True)]
    return tests


@dataclass(frozen=True, slots=True)
class RankedGroup:
    question: str
    latency_ms: int
    rps: int
    n_cores: int
    metric: str
    rank: int  # 1 answers the question (lowest or highest median)
    group: str
    stats: SummaryStats
    relative_to_first: float  # (median - first median) / first median
    p_holm_vs_first: float
    a12_vs_first: float  # P(this pair > first pair) + 0.5 P(tie)
    in_first_group: bool  # first, or not significantly different from the first
    not_different_from: tuple[str, ...]


def rank_groups(
    results: Sequence[RunResult], warmup: int, comparisons: Sequence[Comparison],
    question: ResearchQuestion,
) -> list[RankedGroup]:
    """The pairs of each context ordered by median; rank 1 answers the question."""
    tested: dict[tuple[Context, str, str, str], tuple[float, float]] = {}
    for c in comparisons:
        context = (c.latency_ms, c.rps, c.n_cores)
        tested[(context, c.metric, c.group_a, c.group_b)] = (c.p_holm, c.a12)
        tested[(context, c.metric, c.group_b, c.group_a)] = (c.p_holm, 1.0 - c.a12)
    ranked: list[RankedGroup] = []
    for metric in question.metrics:
        for context, groups in values_by_group(results, warmup, metric).items():
            summaries = {name: summarise(list(values)) for name, values in groups.items()}
            sign = 1.0 if question.first == "lowest" else -1.0
            order = sorted(summaries, key=lambda name: (sign * summaries[name].median, name))
            first = order[0]
            first_median = summaries[first].median
            for rank, name in enumerate(order, start=1):
                p_holm, a12 = tested.get((context, metric, name, first), (math.nan, math.nan))
                similar = tuple(
                    other for other in order if other != name
                    and tested.get((context, metric, name, other), (math.nan, 0.0))[0] >= ALPHA)
                ranked.append(RankedGroup(
                    question.key, *context, metric, rank, name, summaries[name],
                    (summaries[name].median - first_median) / first_median
                    if first_median != 0 else math.nan,
                    p_holm, a12, name == first or p_holm >= ALPHA, similar))
    return ranked


@dataclass(frozen=True, slots=True)
class QuestionSummary:
    question: str
    metric: str
    group: str
    contexts: int
    times_first: int
    times_in_first_group: int
    mean_rank: float


def question_summary(ranked: Sequence[RankedGroup]) -> list[QuestionSummary]:
    """How often each pair answers the question across the contexts."""
    members: dict[tuple[str, str, str], list[RankedGroup]] = defaultdict(list)
    for entry in ranked:
        members[(entry.question, entry.metric, entry.group)].append(entry)
    summary = [
        QuestionSummary(question, metric, group, len(entries),
                        sum(1 for e in entries if e.rank == 1),
                        sum(1 for e in entries if e.in_first_group),
                        sum(e.rank for e in entries) / len(entries))
        for (question, metric, group), entries in members.items()
    ]
    metric_order = {key: i for i, key in enumerate(dict.fromkeys(e.metric for e in ranked))}
    return sorted(summary, key=lambda s: (s.question, metric_order[s.metric], s.mean_rank, s.group))


def relative_values(
    results: Sequence[RunResult], warmup: int, metric: str, n_cores: int,
) -> dict[tuple[str, str], F64Array]:
    """Per-run values pooled over every mocked latency and target rate, per (model, primitive).

    The raw values cannot be pooled: a metric changes far more with the target rate than
    with the pair. Each value is therefore first divided by the typical value of its own
    latency and rate combination (the median of the pairs' medians there), so 1 means
    "typical for that workload" and 2 "twice that". Combinations where the typical value is
    not positive, or with a single pair, are left out.
    """
    by_config: dict[ConfigKey, list[float]] = defaultdict(list)
    for result in results:
        value = result.variants[warmup].scalars[metric]
        if result.run.n_cores == n_cores and math.isfinite(value):
            by_config[result.run.config].append(value)
    workloads: dict[tuple[int, int], list[ConfigKey]] = defaultdict(list)
    for config in by_config:
        workloads[(config.latency_ms, config.rps)].append(config)
    pooled: dict[ConfigKey, list[F64Array]] = defaultdict(list)
    for _, configs in sorted(workloads.items()):
        typical = float(np.median([np.median(by_config[config]) for config in configs]))
        if len(configs) < 2 or not typical > 0:
            continue
        for config in configs:
            pair = ConfigKey(config.model, config.primitive, 0, 0, n_cores)
            pooled[pair].append(np.asarray(by_config[config], dtype=np.float64) / typical)
    return {(pair.model, pair.primitive): np.concatenate(pooled[pair])
            for pair in sorted(pooled, key=group_order)}


@dataclass(frozen=True, slots=True)
class OverallRank:
    question: str
    n_cores: int
    metric: str
    rank: int  # 1 answers the question
    group: str
    stats: SummaryStats  # of the values relative to their workload's typical value
    p_holm_vs_first: float
    a12_vs_first: float  # P(this pair > first pair) + 0.5 P(tie)
    in_first_group: bool
    not_different_from: tuple[str, ...]


def rank_overall(
    results: Sequence[RunResult], warmup: int, question: ResearchQuestion, n_cores: int,
) -> list[OverallRank]:
    """The pairs ranked over all workloads at once, on ``relative_values``.

    Mann-Whitney U on every pairing, Holm-adjusted over the pairings of a metric.
    """
    ranked: list[OverallRank] = []
    for metric in question.metrics:
        groups = {f"{model}/{primitive}": values for (model, primitive), values
                  in relative_values(results, warmup, metric, n_cores).items()}
        names = list(groups)
        pairings = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]
        raw = [mann_whitney(groups[a], groups[b]) for a, b in pairings]
        adjusted = holm_adjust([p for _, p in raw])
        tested: dict[tuple[str, str], tuple[float, float]] = {}
        for (a, b), (u, _), p_holm in zip(pairings, raw, adjusted, strict=True):
            a12 = u / (groups[a].size * groups[b].size)
            tested[(a, b)] = (p_holm, a12)
            tested[(b, a)] = (p_holm, 1.0 - a12)
        summaries = {name: summarise(list(values)) for name, values in groups.items()}
        sign = 1.0 if question.first == "lowest" else -1.0
        order = sorted(summaries, key=lambda name: (sign * summaries[name].median, name))
        for rank, name in enumerate(order, start=1):
            p_holm, a12 = tested.get((name, order[0]), (math.nan, math.nan))
            ranked.append(OverallRank(
                question.key, n_cores, metric, rank, name, summaries[name], p_holm, a12,
                rank == 1 or p_holm >= ALPHA,
                tuple(other for other in order
                      if other != name and tested[(name, other)][0] >= ALPHA)))
    return ranked
