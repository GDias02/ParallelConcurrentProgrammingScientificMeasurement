"""Reduce one run to a ``RunResult``. This is where every metric is defined: throughput,
latency (with the warm-up cut), energy and memory. Runs inside the worker processes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Final, Literal
from zoneinfo import ZoneInfo

import numpy as np
import numpy.typing as npt

from .model import (
    AnalysisSettings,
    F64Array,
    HISTOGRAM_EDGES_NS,
    I64Array,
    MethodStats,
    NS_PER_MS,
    NS_PER_S,
    RowRange,
    RunInfo,
    RunResult,
    VariantResult,
)
from .database import (
    load_memory,
    load_power,
    load_requests,
    PowerSamples,
    RequestArrays,
    worker_connection,
)

# Every timestamp-like value inside [1e18, 4e18] is taken as epoch nanoseconds
# (2001 .. 2096). Anything else (e.g. System.nanoTime) cannot be aligned with the
# wall-clock power and memory samples.
EPOCH_NS_RANGE: Final = (1e18, 4e18)


def nan_scalars(keys: Sequence[str]) -> dict[str, float]:
    return {key: math.nan for key in keys}


def latency_summary(prefix: str, values_ns: I64Array) -> dict[str, float]:
    keys = [f"{prefix}_{suffix}_ms" for suffix in ("mean", "p50", "p95", "p99", "p999", "max")]
    if values_ns.size == 0:
        return nan_scalars(keys)
    as_ms = values_ns.astype(np.float64) / NS_PER_MS
    p50, p95, p99, p999 = np.percentile(as_ms, [50.0, 95.0, 99.0, 99.9])
    numbers = [float(as_ms.mean()), float(p50), float(p95), float(p99), float(p999),
               float(as_ms.max())]
    return dict(zip(keys, numbers, strict=True))


def latency_histogram(values_ns: I64Array) -> I64Array:
    clipped = np.clip(values_ns.astype(np.float64), HISTOGRAM_EDGES_NS[0], HISTOGRAM_EDGES_NS[-1])
    counts, _ = np.histogram(clipped, bins=HISTOGRAM_EDGES_NS)
    return counts.astype(np.int64)


def throughput_metrics(
    requests: RequestArrays, mask: npt.NDArray[np.bool_], window_start_ns: int,
    window_end_ns: int, rps: int,
) -> dict[str, float]:
    window_s = (window_end_ns - window_start_ns) / NS_PER_S
    recorded = int(mask.sum())
    dispatch = requests.start + requests.startup
    in_window = (dispatch >= window_start_ns) & (dispatch < window_end_ns)
    dispatched = int(in_window.sum())
    n_seconds = max(int(math.floor(window_s)), 1)
    second_index = (dispatch[in_window] - window_start_ns) // NS_PER_S
    per_second = np.bincount(second_index[second_index < n_seconds], minlength=n_seconds)
    per_second_f = per_second.astype(np.float64)
    mean_rate = float(per_second_f.mean())
    backlog = 0.0
    if recorded:
        backlog = max(0.0, float(dispatch[mask].max() - window_end_ns) / NS_PER_S)
    return {
        "scheduled_requests": float(recorded),
        "scheduled_ratio": recorded / (rps * window_s),
        "achieved_rps": dispatched / window_s,
        "throughput_ratio": dispatched / window_s / rps,
        "dispatch_rate_cv": float(per_second_f.std(ddof=1) / mean_rate)
        if mean_rate > 0 and n_seconds > 1 else math.nan,
        "dispatch_rate_min_ratio": float(per_second_f.min()) / rps,
        "dispatch_backlog_s": backlog,
    }


def power_metrics(
    process: PowerSamples | None, system: PowerSamples | None, recorded_requests: float,
) -> dict[str, float]:
    out = nan_scalars([
        "process_energy_j", "process_power_mean_w", "process_power_median_w",
        "process_power_std_w", "process_cpu_usage_mean", "process_energy_per_request_mj",
        "system_energy_j", "system_power_mean_w", "process_power_samples",
        "process_power_invalid_samples",
    ])
    if process is not None:
        # TTV-2: per-PID power is PowerJoular's CPU-share estimate; -1 rows are dropped.
        valid = (process.power_w >= 0.0) & (process.cpu_usage >= 0.0)
        power = process.power_w[valid]
        out["process_power_invalid_samples"] = float((~valid).sum())
        out["process_power_samples"] = float(power.size)
        if power.size:
            # One PowerJoular row per ~1 s cycle whose power is already averaged over the
            # measured cycle duration, so energy = sum(P_i x 1 s).
            energy = float(power.sum())
            out["process_energy_j"] = energy
            out["process_power_mean_w"] = float(power.mean())
            out["process_power_median_w"] = float(np.median(power))
            out["process_power_std_w"] = float(power.std(ddof=1)) if power.size > 1 else math.nan
            out["process_cpu_usage_mean"] = float(process.cpu_usage[valid].mean())
            if recorded_requests > 0:
                out["process_energy_per_request_mj"] = energy / recorded_requests * 1000.0
    if system is not None:
        power = system.power_w[system.power_w >= 0.0]
        if power.size:
            out["system_energy_j"] = float(power.sum())
            out["system_power_mean_w"] = float(power.mean())
    return out


def memory_metrics(memory: tuple[F64Array, F64Array] | None) -> dict[str, float]:
    out = nan_scalars(["rss_mean_mib", "rss_std_mib", "rss_median_mib", "rss_peak_mib",
                       "memory_samples"])
    if memory is None:
        return out
    _, rss = memory
    out["memory_samples"] = float(rss.size)
    if rss.size:
        out["rss_mean_mib"] = float(rss.mean())
        out["rss_std_mib"] = float(rss.std(ddof=1)) if rss.size > 1 else math.nan
        out["rss_median_mib"] = float(np.median(rss))
        out["rss_peak_mib"] = float(rss.max())
    return out


def method_breakdown(requests: RequestArrays, mask: npt.NDArray[np.bool_]) -> dict[str, MethodStats]:
    result: dict[str, MethodStats] = {}
    for code, name in enumerate(requests.method_names):
        selected = requests.response[mask & (requests.method == code)]
        if selected.size == 0:
            continue
        p50, p99 = np.percentile(selected.astype(np.float64) / NS_PER_MS, [50.0, 99.0])
        result[name] = MethodStats(int(selected.size), float(p50), float(p99))
    return result


def analyse_run(
    database: Path, run: RunInfo, settings: AnalysisSettings, row_range: RowRange | None
) -> RunResult:
    connection = worker_connection(database)
    tz = ZoneInfo(settings.local_timezone)
    warnings: list[str] = []

    # TTV-1: this experiment stores System.nanoTime, so is_epoch is False and power and
    # memory are timed from their own first sample (~JVM launch), not from the first
    # request. The epoch branch is kept for data recorded with wall-clock start times.
    is_epoch = EPOCH_NS_RANGE[0] <= run.start_time_ns <= EPOCH_NS_RANGE[1]
    origin_epoch_s = run.start_time_ns / NS_PER_S if is_epoch else None
    alignment: Literal["epoch", "relative"] = "epoch" if is_epoch else "relative"

    requests = load_requests(connection, run.run_id, row_range)
    process_power = load_power(connection, "process_power_metrics", run.run_id, origin_epoch_s)
    system_power = load_power(connection, "power_metrics", run.run_id, origin_epoch_s)
    memory = load_memory(connection, run.run_id, origin_epoch_s, tz)
    if requests.start.size == 0:
        warnings.append("no request rows")
    if process_power is None:
        warnings.append("no process power rows")
    if memory is None:
        warnings.append("no memory rows")

    run_start = run.start_time_ns
    window_end = run_start + settings.duration_s * NS_PER_S
    in_run = (requests.start >= run_start) & (requests.start <= window_end)

    # Throughput, power and memory describe the whole run: no warm-up cut.
    # TTV-1: power and memory cover the whole monitoring recording, JVM start-up included.
    whole_run = throughput_metrics(requests, in_run, run_start, window_end, run.rps)
    whole_run |= power_metrics(process_power, system_power, whole_run["scheduled_requests"])
    whole_run |= memory_metrics(memory)

    # Position of each request in schedule order (rows are stored in completion order).
    rank = np.empty(requests.start.size, dtype=np.int64)
    rank[np.argsort(requests.start, kind="stable")] = np.arange(requests.start.size)

    variants: dict[int, VariantResult] = {}
    for warmup in settings.warmup_requests:
        mask = in_run & (rank >= warmup)
        if requests.start.size and not mask.any():
            warnings.append(f"no requests left after dropping the first {warmup}")
        scalars = dict(whole_run)
        startup = requests.startup[mask]
        response = requests.response[mask]
        scalars |= latency_summary("startup", startup)
        scalars |= latency_summary("response", response)
        e2e = startup + response  # TTV-3: lower bound on end-to-end latency
        if e2e.size:
            p50, p99 = np.percentile(e2e.astype(np.float64) / NS_PER_MS, [50.0, 99.0])
            scalars |= {"e2e_p50_ms": float(p50), "e2e_p99_ms": float(p99)}
        else:
            scalars |= nan_scalars(["e2e_p50_ms", "e2e_p99_ms"])
        variants[warmup] = VariantResult(
            scalars=scalars,
            methods=method_breakdown(requests, mask),
            startup_histogram=latency_histogram(startup),
            response_histogram=latency_histogram(response),
        )

    return RunResult(run, variants, alignment, warnings)


def analyse_run_task(
    database: Path, run: RunInfo, settings: AnalysisSettings, row_range: RowRange | None
) -> RunResult:
    return analyse_run(database, run, settings, row_range)
