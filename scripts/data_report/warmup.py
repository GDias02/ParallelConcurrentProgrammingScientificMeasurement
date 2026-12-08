"""Warm-up analysis: how latency changes with a request's position in its run, and what
each warm-up cut leaves in the statistics the report publishes. This is the evidence
behind the ``--warmup-requests`` value; ``generate-warmup-analysis.py`` writes it out.

Definitions
  position      rank of a request within its run by scheduled time, from 0: the order the
                warm-up cut uses (a cut of N drops positions 0 .. N-1)
  bin           the requests between two consecutive positions of ``WarmupSettings.edges``;
                every cut is also a bin start, so "at position N" is the bin starting at N
  steady level  a statistic over the second half of a run's requests
  ratio         a statistic of a bin, or of everything after a cut, divided by the same
                run's steady level: 1 is steady, 2 is twice as slow
  settled from  the first position from which every later bin's ratio (median over the
                runs) stays within a tolerance of 1
  drift         last quarter of the run against the third quarter, minus 1; far from 0
                means the run has no steady level, which no cut can repair

Unit of analysis: one run, as everywhere else. Every statistic and ratio is computed per
run and then described over the runs of a configuration by its median and quartiles.
"""

from __future__ import annotations

import math
import warnings
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeAlias

import numpy as np

from .model import ConfigKey, F64Array, NS_PER_MS, NS_PER_S, RowRange, RunInfo
from .database import load_requests, worker_connection
from .tables import config_columns

# Bump whenever WarmupProfile or how it is computed changes: old caches are then recomputed.
WARMUP_CACHE_VERSION: Final = 1
MEASURES: Final = ("startup", "response")
BIN_STATISTICS: Final = ("p50", "p99", "mean")
CUT_STATISTICS: Final = (*BIN_STATISTICS, "max")  # a bin's maximum is one request: not kept
MIN_REQUESTS: Final = 10        # fewer in a bin or after a cut: no statistic
MIN_REQUESTS_P99: Final = 200   # fewer: no 99th percentile
TOLERANCES: Final = (0.10, 0.25)
# About five bins per decade; the last bin runs to the end of the run.
DEFAULT_EDGES: Final = (
    0, 10, 25, 50, 100, 250, 500, 1_000, 1_600, 2_500, 4_000, 6_300, 10_000, 16_000, 25_000,
    40_000, 63_000, 100_000, 160_000, 250_000, 400_000, 630_000, 1_000_000, 1_600_000,
)


@dataclass(frozen=True, slots=True)
class WarmupSettings:
    duration_s: int
    edges: tuple[int, ...]  # bin starts, ascending from 0
    cuts: tuple[int, ...]   # warm-up cuts to evaluate, ascending; each is also a bin start

    @classmethod
    def build(cls, duration_s: int, cuts: Sequence[int],
              edges: Sequence[int] = DEFAULT_EDGES) -> WarmupSettings:
        return cls(duration_s, tuple(sorted({0, *edges, *cuts})), tuple(sorted(set(cuts))))

    def fingerprint(self) -> tuple[object, ...]:
        return ("warmup", WARMUP_CACHE_VERSION, self.duration_s, self.edges, self.cuts)


@dataclass(slots=True)
class WarmupProfile:
    """One run. Latencies in ms; NaN where there are too few requests for the statistic."""

    run: RunInfo
    requests: int
    bins: F64Array      # [measure, bin, bin statistic]
    steady: F64Array    # [measure, cut statistic], second half of the run
    quarters: F64Array  # [measure, third or last quarter, bin statistic]
    cuts: F64Array      # [measure, cut, cut statistic], everything after the cut


def describe(values: F64Array) -> tuple[float, float, float, float]:
    """p50, p99, mean and max, in the order of CUT_STATISTICS."""
    if values.size < MIN_REQUESTS:
        return math.nan, math.nan, math.nan, math.nan
    p99 = float(np.percentile(values, 99.0)) if values.size >= MIN_REQUESTS_P99 else math.nan
    return float(np.median(values)), p99, float(values.mean()), float(values.max())


def profile_run(
    database: Path, run: RunInfo, settings: WarmupSettings, row_range: RowRange | None
) -> WarmupProfile:
    requests = load_requests(worker_connection(database), run.run_id, row_range)
    # Same order and same window as the warm-up cut in analysis.analyse_run.
    order = np.argsort(requests.start, kind="stable")
    start = requests.start[order]
    window_end = run.start_time_ns + settings.duration_s * NS_PER_S
    in_run = (start >= run.start_time_ns) & (start <= window_end)
    size = int(start.size)
    half, three_quarters = size // 2, size * 3 // 4
    bin_ends = (*settings.edges[1:], size)

    n_bin = len(BIN_STATISTICS)
    bins = np.full((len(MEASURES), len(settings.edges), n_bin), math.nan)
    steady = np.full((len(MEASURES), len(CUT_STATISTICS)), math.nan)
    quarters = np.full((len(MEASURES), 2, n_bin), math.nan)
    cuts = np.full((len(MEASURES), len(settings.cuts), len(CUT_STATISTICS)), math.nan)
    for measure, raw in enumerate((requests.startup, requests.response)):
        values = raw[order].astype(np.float64) / NS_PER_MS

        def between(first: int, last: int, values: F64Array = values) -> F64Array:
            return values[first:last][in_run[first:last]]

        for index, (first, last) in enumerate(zip(settings.edges, bin_ends, strict=True)):
            bins[measure, index] = describe(between(first, last))[:n_bin]
        steady[measure] = describe(between(half, size))
        quarters[measure, 0] = describe(between(half, three_quarters))[:n_bin]
        quarters[measure, 1] = describe(between(three_quarters, size))[:n_bin]
        for index, cut in enumerate(settings.cuts):
            cuts[measure, index] = describe(between(cut, size))
    return WarmupProfile(run, int(in_run.sum()), bins, steady, quarters, cuts)


@dataclass(frozen=True, slots=True)
class ConfigWarmup:
    """One configuration. The last axis is median, first and third quartile over its runs."""

    config: ConfigKey
    n_runs: int
    requests: float       # median requests per run
    bin_value: F64Array   # [measure, bin, bin statistic, 3] ms
    bin_ratio: F64Array   # [measure, bin, bin statistic, 3]
    steady: F64Array      # [measure, cut statistic, 3] ms
    drift: F64Array       # [measure, bin statistic, 3]
    cut_value: F64Array   # [measure, cut, cut statistic, 3] ms
    cut_ratio: F64Array   # [measure, cut, cut statistic, 3]


def over_runs(per_run: F64Array) -> F64Array:
    """Median and quartiles along the first axis (the runs), moved to the last axis."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN: bins past the end of the run
        described: F64Array = np.nanpercentile(per_run, (50.0, 25.0, 75.0), axis=0)
    return np.moveaxis(described, 0, -1)


def bin_ratios(members: Sequence[WarmupProfile]) -> F64Array:
    """Each run's bins divided by its own steady level: [run, measure, bin, bin statistic]."""
    bins = np.stack([p.bins for p in members])
    steady = np.stack([p.steady for p in members])
    with np.errstate(divide="ignore", invalid="ignore"):
        ratios: F64Array = bins / steady[:, :, None, :len(BIN_STATISTICS)]
    return ratios


RateKey: TypeAlias = tuple[str, str, int, int]  # model, primitive, target rate, cores


def bin_ratio_by_rate(profiles: Sequence[WarmupProfile]) -> dict[RateKey, F64Array]:
    """The mocked latencies pooled: per pair and target rate, the bin ratios over all its
    runs, as [measure, bin, bin statistic, median q1 q3]."""
    grouped: dict[RateKey, list[WarmupProfile]] = defaultdict(list)
    for profile in profiles:
        run = profile.run
        grouped[run.model, run.primitive, run.rps, run.n_cores].append(profile)
    return {key: over_runs(bin_ratios(members)) for key, members in sorted(grouped.items())}


def summarise_warmup(profiles: Sequence[WarmupProfile]) -> list[ConfigWarmup]:
    grouped: dict[ConfigKey, list[WarmupProfile]] = defaultdict(list)
    for profile in profiles:
        grouped[profile.run.config].append(profile)
    summaries: list[ConfigWarmup] = []
    for config, members in sorted(grouped.items()):
        bins = np.stack([p.bins for p in members])
        steady = np.stack([p.steady for p in members])
        quarters = np.stack([p.quarters for p in members])
        cuts = np.stack([p.cuts for p in members])
        with np.errstate(divide="ignore", invalid="ignore"):
            drift = quarters[:, :, 1] / quarters[:, :, 0] - 1.0
            cut_ratio = cuts / steady[:, :, None, :]
        summaries.append(ConfigWarmup(
            config, len(members), float(np.median([p.requests for p in members])),
            over_runs(bins), over_runs(bin_ratios(members)), over_runs(steady), over_runs(drift),
            over_runs(cuts), over_runs(cut_ratio)))
    return summaries


def settled_from(ratios: F64Array, edges: Sequence[int], tolerance: float) -> int | None:
    """First position from which every later bin is within the tolerance of 1; None if the
    last bin still is not."""
    valid = np.flatnonzero(np.isfinite(ratios))
    outside = [int(i) for i in valid if abs(float(ratios[i]) - 1.0) > tolerance]
    later = valid[valid > outside[-1]] if outside else valid
    return edges[int(later[0])] if later.size else None


def is_settled(summary: ConfigWarmup, settings: WarmupSettings, measure: int, statistic: int,
               cut: int, tolerance: float) -> bool:
    position = settled_from(summary.bin_ratio[measure, :, statistic, 0], settings.edges, tolerance)
    return position is not None and position <= cut


def percent(tolerance: float) -> str:
    return f"{round(tolerance * 100)}pct"


def spread(prefix: str, values: F64Array) -> dict[str, object]:
    """Columns for a median, first quartile, third quartile triple."""
    return {f"{prefix}_median": float(values[0]), f"{prefix}_q1": float(values[1]),
            f"{prefix}_q3": float(values[2])}


def position_curve_rows(
    summaries: Sequence[ConfigWarmup], settings: WarmupSettings,
) -> list[dict[str, object]]:
    """The curve itself: one row per configuration, measure, statistic and bin."""
    rows: list[dict[str, object]] = []
    for summary in summaries:
        run_length = summary.config.rps * settings.duration_s
        ends = (*settings.edges[1:], run_length)
        for m, measure in enumerate(MEASURES):
            for s, statistic in enumerate(BIN_STATISTICS):
                for b, (first, last) in enumerate(zip(settings.edges, ends, strict=True)):
                    if not math.isfinite(summary.bin_value[m, b, s, 0]):
                        continue
                    rows.append(config_columns(summary.config) | {
                        "measure": measure,
                        "statistic": statistic,
                        "position_from": first,
                        "position_to": min(last, run_length),
                        "seconds_from": first / summary.config.rps,
                        "n_runs": summary.n_runs,
                    } | spread("latency_ms", summary.bin_value[m, b, s])
                      | spread("ratio_to_steady", summary.bin_ratio[m, b, s]))
    return rows


def settling_rows(
    summaries: Sequence[ConfigWarmup], settings: WarmupSettings,
) -> list[dict[str, object]]:
    """Where each configuration settles: one row per configuration, measure and statistic."""
    rows: list[dict[str, object]] = []
    for summary in summaries:
        for m, measure in enumerate(MEASURES):
            for s, statistic in enumerate(BIN_STATISTICS):
                row = config_columns(summary.config) | {
                    "measure": measure,
                    "statistic": statistic,
                    "n_runs": summary.n_runs,
                    "requests_per_run_median": round(summary.requests),
                } | spread("steady_ms", summary.steady[m, s])
                for tolerance in TOLERANCES:
                    position = settled_from(summary.bin_ratio[m, :, s, 0], settings.edges, tolerance)
                    row |= {
                        f"settled_within_{percent(tolerance)}_from": position,
                        f"settled_within_{percent(tolerance)}_seconds":
                            None if position is None else position / summary.config.rps,
                    }
                rows.append(row | spread("drift", summary.drift[m, s]))
    return rows


def cut_rows(
    summaries: Sequence[ConfigWarmup], settings: WarmupSettings, candidates: Sequence[int],
) -> list[dict[str, object]]:
    """Each cut in each configuration: what it drops, the latency at that position, and how
    far the statistic over the rest of the run is from the steady level."""
    rows: list[dict[str, object]] = []
    for summary in summaries:
        for m, measure in enumerate(MEASURES):
            for s, statistic in enumerate(CUT_STATISTICS):
                per_bin = s < len(BIN_STATISTICS)
                for c, cut in enumerate(settings.cuts):
                    row = config_columns(summary.config) | {
                        "measure": measure,
                        "statistic": statistic,
                        "cut": cut,
                        "candidate": cut in candidates,
                        "seconds_dropped": cut / summary.config.rps,
                        "share_of_run_dropped": cut / summary.requests,
                    }
                    at_cut = (summary.bin_ratio[m, settings.edges.index(cut), s] if per_bin
                              else np.full(3, math.nan))
                    row |= spread("at_cut_ratio", at_cut)
                    for tolerance in TOLERANCES:
                        row[f"settled_within_{percent(tolerance)}"] = (
                            is_settled(summary, settings, m, s, cut, tolerance) if per_bin else None)
                    rows.append(row | spread("after_cut_ms", summary.cut_value[m, c, s])
                                | spread("after_cut_ratio", summary.cut_ratio[m, c, s]))
    return rows


# How the configurations are grouped in the summary of the cuts.
GROUPINGS: Final[tuple[tuple[str, Callable[[ConfigKey], str]], ...]] = (
    ("all", lambda config: "all"),
    ("rps", lambda config: str(config.rps)),
    ("latency_ms", lambda config: str(config.latency_ms)),
    ("latency_ms x rps", lambda config: f"{config.latency_ms} x {config.rps}"),
    ("primitive", lambda config: config.primitive),
    ("model", lambda config: config.model),
    ("model/primitive", lambda config: f"{config.model}/{config.primitive}"),
)


def furthest_from_one(ratios: F64Array) -> float:
    finite = ratios[np.isfinite(ratios)]
    return float(finite[np.argmax(np.abs(finite - 1.0))]) if finite.size else math.nan


def cut_summary_rows(
    summaries: Sequence[ConfigWarmup], settings: WarmupSettings, candidates: Sequence[int],
) -> list[dict[str, object]]:
    """The cuts over groups of configurations: by rate, by mocked latency, by pair..."""
    rows: list[dict[str, object]] = []
    for grouped_by, key in GROUPINGS:
        groups: dict[str, list[ConfigWarmup]] = defaultdict(list)
        for summary in summaries:
            groups[key(summary.config)].append(summary)
        for group, members in groups.items():
            for m, measure in enumerate(MEASURES):
                for s, statistic in enumerate(CUT_STATISTICS):
                    per_bin = s < len(BIN_STATISTICS)
                    for c, cut in enumerate(settings.cuts):
                        row: dict[str, object] = {
                            "grouped_by": grouped_by,
                            "group": group,
                            "measure": measure,
                            "statistic": statistic,
                            "cut": cut,
                            "candidate": cut in candidates,
                            "n_configs": len(members),
                            "share_of_run_dropped_max": max(cut / x.requests for x in members),
                        }
                        for tolerance in TOLERANCES:
                            row[f"configs_settled_within_{percent(tolerance)}"] = (
                                sum(is_settled(x, settings, m, s, cut, tolerance) for x in members)
                                if per_bin else None)
                        at_cut = (np.array([x.bin_ratio[m, settings.edges.index(cut), s, 0]
                                            for x in members]) if per_bin else np.array([]))
                        after = np.array([x.cut_ratio[m, c, s, 0] for x in members])
                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore", RuntimeWarning)  # nothing finite
                            row |= {
                                "at_cut_ratio_median": float(np.nanmedian(at_cut)) if per_bin
                                else None,
                                "at_cut_ratio_max": float(np.nanmax(at_cut)) if per_bin else None,
                                "after_cut_ratio_median": float(np.nanmedian(after)),
                                "after_cut_ratio_furthest_from_1": furthest_from_one(after),
                            }
                        rows.append(row)
    return rows
