#!/usr/bin/env python3
"""Statistical analysis and SVG figures for the JVM concurrency load-tester experiment.

Reads the processed SQLite database written by ``post_experiment_data_processing.py``
(tables ``runs``, ``request_response_metrics``, ``power_metrics``,
``process_power_metrics`` and ``memory_consumption``) and writes CSV tables and SVG
figures, once for every ``--warmup-requests`` value.

Warm-up: the first N requests of each run (the N earliest by scheduled time, default 200)
are left out of the latency metrics (startup, response, end-to-end, per-method, ECDFs).
Throughput, power and memory always describe the whole run: throughput is the number of
requests made divided by the theoretical number, rps x duration.

Memory model (the database is ~90 GB): request rows are never loaded all at once.
Each run (at most rps x duration = 2.5 M rows) is read on its own, reduced to a small
``RunResult`` (scalars, log-binned latency histograms) and discarded.
Results are cached on disk, so a second invocation only re-plots.

Finding a run's rows without an index: post_experiment_data_processing.py inserts each
run's requests in one executemany into an append-only table, so every run occupies one
contiguous block of rowids. ``find_row_ranges`` locates each block with a few thousand
rowid lookups (seconds, read-only, no sort), and runs are then read by rowid range. An
index on request_response_metrics(run_id) would cost a full sort of ~1.6e9 rows and
~30-50 GB of disk; it is only built with --create-index, and used if it already exists.
If the contiguity assumption is ever violated the script stops and says so.

Unit of analysis: one run. Requests are summarised per run first; statistics compare
the 30 per-run values of each configuration (Georges et al., 2007). Request-level data
is only used for distributions (ECDFs), never as independent samples in a test.

Definitions
  scheduled time   request_response_metrics.start_time (ns)
  dispatch time    start_time + thread_startup_latency (when the request thread launched)
  startup latency  thread_startup_latency (launch delay of the primitive)
  response time    response_time (measured inside the request thread)
  end-to-end (lb)  startup latency + response time; a lower bound, as the delay between
                   launching the request thread and its first instruction is not measured
  process power    PowerJoular 2 per-PID estimate: package RAPL power x PID CPU share

Threats to validity (mention these in the report; search the code for "TTV")
  TTV-1 Clock mismatch. runs.start_time and request start_time use System.nanoTime
        (monotonic, no wall-clock meaning), while power samples carry Unix seconds and
        memory samples HH:MM:SS. The two cannot be aligned, so power and memory are
        timed from their first sample (~JVM launch). Consequence: energy, power and RSS
        cover the whole monitoring recording, JVM start-up included; the request-count
        warm-up cut cannot be applied to them (N requests span well under one sample).
        Suggested wording: "Power and memory samples carry wall-clock timestamps while
        request timestamps use a monotonic clock, so these metrics cover the whole
        monitoring recording, JVM start-up included, and no warm-up cut is applied."
        The experiment cannot be re-run. Possible mitigation if needed: estimate the
        first request from the jump in process CPU usage (an estimate; state it as such).
  TTV-2 Process energy is an estimate, not a measurement: PowerJoular 2 attributes
        package power to the PID by its share of CPU time. Package domain only (cores,
        caches, memory controller); DRAM is not included. Rows of -1 (PID unreadable)
        are dropped.
  TTV-3 Startup + response is a lower bound on end-to-end latency: the delay between
        launching the request thread and its t0 = time() is not measured.
  TTV-4 RSS is resident physical memory, not heap in use. The JVM rarely returns touched
        pages, so RSS tends to rise and plateau; heap is not pre-touched (no
        -XX:+AlwaysPreTouch). Memory samples have 1 s timestamp resolution (2 per second).
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import pickle
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Final, Literal, TypeAlias
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("svg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import numpy.typing as npt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, MaxNLocator, NullFormatter  # noqa: E402
from scipy import stats  # noqa: E402

F64Array: TypeAlias = npt.NDArray[np.float64]
I64Array: TypeAlias = npt.NDArray[np.int64]

# ============================================================================
# Constants
# ============================================================================

CACHE_VERSION: Final = 3
NS_PER_S: Final = 1_000_000_000
NS_PER_MS: Final = 1_000_000
KIB_PER_MIB: Final = 1024.0

# Log-spaced latency histogram edges: 100 ns .. 100 s, 40 bins per decade.
HISTOGRAM_EDGES_NS: Final[F64Array] = np.logspace(2.0, 11.0, 9 * 40 + 1)

# Every timestamp-like value inside [1e18, 4e18] is taken as epoch nanoseconds
# (2001 .. 2096). Anything else (e.g. System.nanoTime) cannot be aligned with the
# wall-clock power and memory samples.
EPOCH_NS_RANGE: Final = (1e18, 4e18)

MODELS: Final = ("fork-join", "master-worker")
PRIMITIVES: Final = ("threads", "virtual-threads", "coroutines")

# Categorical slots 1-3 of the reference palette; validated all-pairs (light mode).
PRIMITIVE_COLORS: Final[dict[str, str]] = {
    "threads": "#257de0",
    "virtual-threads": "#f47230",
    "coroutines": "#00b894",
}
FALLBACK_COLOR: Final = "#666666"
TEXT_PRIMARY: Final = "#191919"
TEXT_SECONDARY: Final = "#666666"
GRID_COLOR: Final = "#e5e5e5"
SURFACE: Final = "#ffffff"

Better = Literal["higher", "lower", "neutral"]


@dataclass(frozen=True, slots=True)
class MetricSpec:
    key: str
    label: str
    unit: str
    better: Better
    compare: bool = False  # included in the pairwise statistical comparisons
    log_scale: bool = False


METRICS: Final[tuple[MetricSpec, ...]] = (
    # --- throughput -------------------------------------------------------------
    MetricSpec("scheduled_requests", "Requests made, whole run", "requests", "neutral"),
    MetricSpec("scheduled_ratio", "Requests made / theoretical", "ratio", "higher", True),
    MetricSpec("achieved_rps", "Achieved dispatch rate", "req/s", "higher"),
    MetricSpec("throughput_ratio", "Achieved / target rate", "ratio", "higher", True),
    MetricSpec("dispatch_rate_cv", "Per-second dispatch rate CV", "ratio", "lower", True),
    MetricSpec("dispatch_rate_min_ratio", "Slowest second / target rate", "ratio", "higher"),
    MetricSpec("dispatch_backlog_s", "Dispatch backlog after run", "s", "lower"),
    # --- latency ----------------------------------------------------------------
    MetricSpec("startup_mean_ms", "Startup latency, mean", "ms", "lower", log_scale=True),
    MetricSpec("startup_p50_ms", "Startup latency, p50", "ms", "lower", True, True),
    MetricSpec("startup_p95_ms", "Startup latency, p95", "ms", "lower", log_scale=True),
    MetricSpec("startup_p99_ms", "Startup latency, p99", "ms", "lower", True, True),
    MetricSpec("startup_p999_ms", "Startup latency, p99.9", "ms", "lower", log_scale=True),
    MetricSpec("startup_max_ms", "Startup latency, max", "ms", "lower", log_scale=True),
    MetricSpec("response_mean_ms", "Response time, mean", "ms", "lower", log_scale=True),
    MetricSpec("response_p50_ms", "Response time, p50", "ms", "lower", True, True),
    MetricSpec("response_p95_ms", "Response time, p95", "ms", "lower", log_scale=True),
    MetricSpec("response_p99_ms", "Response time, p99", "ms", "lower", True, True),
    MetricSpec("response_p999_ms", "Response time, p99.9", "ms", "lower", log_scale=True),
    MetricSpec("response_max_ms", "Response time, max", "ms", "lower", log_scale=True),
    MetricSpec("e2e_p50_ms", "Startup + response, p50", "ms", "lower", True, True),
    MetricSpec("e2e_p99_ms", "Startup + response, p99", "ms", "lower", True, True),
    # --- energy -----------------------------------------------------------------
    MetricSpec("process_energy_j", "Process energy", "J", "lower", True),
    MetricSpec("process_power_mean_w", "Process power, mean", "W", "lower", True),
    MetricSpec("process_power_median_w", "Process power, median", "W", "lower"),
    MetricSpec("process_power_std_w", "Process power, std. dev.", "W", "neutral"),
    MetricSpec("process_cpu_usage_mean", "Process CPU share, mean", "fraction", "neutral"),
    MetricSpec("process_energy_per_request_mj", "Process energy per request", "mJ", "lower", True),
    MetricSpec("system_energy_j", "System CPU energy", "J", "lower"),
    MetricSpec("system_power_mean_w", "System CPU power, mean", "W", "lower"),
    MetricSpec("process_power_samples", "Valid process power samples", "samples", "neutral"),
    MetricSpec("process_power_invalid_samples", "Invalid (-1) process power samples", "samples", "neutral"),
    # --- memory -----------------------------------------------------------------
    MetricSpec("rss_mean_mib", "RSS, mean", "MiB", "lower", True),
    MetricSpec("rss_std_mib", "RSS, std. dev.", "MiB", "neutral"),
    MetricSpec("rss_median_mib", "RSS, median", "MiB", "lower", True),
    MetricSpec("rss_peak_mib", "RSS, peak", "MiB", "lower", True),
    MetricSpec("memory_samples", "Memory samples", "samples", "neutral"),
)
METRIC_BY_KEY: Final[dict[str, MetricSpec]] = {metric.key: metric for metric in METRICS}

RQ2_METRICS: Final = ("throughput_ratio", "achieved_rps", "scheduled_ratio", "dispatch_rate_cv")
RQ3_METRICS: Final = (
    "startup_p50_ms",
    "startup_p99_ms",
    "response_p50_ms",
    "response_p99_ms",
    "e2e_p50_ms",
    "e2e_p99_ms",
)

# Per-run metrics that come from the power and memory monitors.
MONITOR_METRIC_PREFIXES: Final = ("process_", "system_", "rss_", "memory_")
# Per-run metrics the warm-up cut applies to; every other metric covers the whole run.
LATENCY_METRIC_PREFIXES: Final = ("startup_", "response_", "e2e_")

# Metrics drawn as one figure each, per warm-up variant.
FIGURE_METRICS: Final = (
    "throughput_ratio",
    "scheduled_ratio",
    "dispatch_rate_cv",
    "dispatch_backlog_s",
    "startup_p50_ms",
    "startup_p99_ms",
    "response_p50_ms",
    "response_p99_ms",
    "e2e_p99_ms",
    "process_energy_j",
    "process_power_mean_w",
    "process_energy_per_request_mj",
    "process_cpu_usage_mean",
    "rss_mean_mib",
    "rss_median_mib",
    "rss_peak_mib",
)

# Small tables (~100k rows): indexing them takes seconds.
INDEXES: Final[tuple[tuple[str, str, str], ...]] = (
    ("idx_power_metrics_run", "power_metrics", "run_id"),
    ("idx_process_power_metrics_run", "process_power_metrics", "run_id"),
    ("idx_memory_consumption_run", "memory_consumption", "run_id"),
)
# Large table: only with --create-index (full sort of the table, ~30-50 GB on disk).
REQUEST_INDEX: Final = ("idx_request_response_metrics_run", "request_response_metrics", "run_id")

RowRange: TypeAlias = tuple[int, int]  # first and last rowid of a run's requests

# ============================================================================
# Data model
# ============================================================================


@dataclass(frozen=True, slots=True, order=True)
class ConfigKey:
    model: str
    primitive: str
    latency_ms: int
    rps: int
    n_cores: int

    @property
    def experiment(self) -> str:
        return f"{self.model}-{self.primitive}"


@dataclass(frozen=True, slots=True)
class RunInfo:
    run_id: int
    start_time_ns: int
    end_time_ns: int
    name: str
    model: str
    primitive: str
    latency_ms: int
    n_cores: int
    rps: int

    @property
    def config(self) -> ConfigKey:
        return ConfigKey(self.model, self.primitive, self.latency_ms, self.rps, self.n_cores)


@dataclass(frozen=True, slots=True)
class AnalysisSettings:
    duration_s: int
    warmup_requests: tuple[int, ...]  # requests dropped per run; all greater than zero
    local_timezone: str

    def fingerprint(self) -> tuple[object, ...]:
        return (CACHE_VERSION, self.duration_s, self.warmup_requests, self.local_timezone)


@dataclass(slots=True)
class MethodStats:
    count: int
    response_p50_ms: float
    response_p99_ms: float


@dataclass(slots=True)
class VariantResult:
    """All per-run numbers for one warm-up cut (the cut only affects latency numbers)."""

    scalars: dict[str, float]
    methods: dict[str, MethodStats]
    startup_histogram: I64Array
    response_histogram: I64Array


@dataclass(slots=True)
class RunResult:
    run: RunInfo
    variants: dict[int, VariantResult]
    alignment: Literal["epoch", "relative"]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SummaryStats:
    n: int
    mean: float
    std: float
    ci95_low: float
    ci95_high: float
    median: float
    minimum: float
    maximum: float


Summaries: TypeAlias = dict[ConfigKey, dict[str, SummaryStats]]

# ============================================================================
# Database preparation
# ============================================================================


def table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def index_exists(connection: sqlite3.Connection, index: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?", (index,)
    ).fetchone()
    return row is not None


def ensure_indexes(
    database: Path, create: bool, indexes: Sequence[tuple[str, str, str]] = INDEXES
) -> None:
    """Create per-run indexes once (small tables by default)."""
    with sqlite3.connect(database) as connection:
        for index, table, columns in indexes:
            if not table_exists(connection, table) or index_exists(connection, index):
                continue
            if not create:
                print(f"[WARNING] Index {index} missing and --no-create-index given; "
                      f"reading {table} will scan that table for every run")
                continue
            if table == REQUEST_INDEX[1]:
                print(f"[INFO] Creating index {index} on {table}({columns}): sorts the whole "
                      f"table; can take an hour or more and ~30-50 GB of disk plus as much "
                      f"temporary space in SQLITE_TMPDIR (default /tmp)")
            else:
                print(f"[INFO] Creating index {index} on {table}({columns})")
            started = time.monotonic()
            connection.execute(f"CREATE INDEX IF NOT EXISTS {index} ON {table}({columns})")
            connection.commit()
            print(f"[OK] Created {index} in {time.monotonic() - started:.0f}s")


def has_run_id_index(database: Path) -> bool:
    """True if some index on request_response_metrics starts with run_id."""
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        indexes = connection.execute("PRAGMA index_list(request_response_metrics)").fetchall()
        for index in indexes:
            columns = connection.execute(f"PRAGMA index_info('{index[1]}')").fetchall()
            if columns and min(columns)[2] == "run_id":
                return True
    return False


class RowLayoutError(RuntimeError):
    """A run's requests are not one contiguous rowid block."""


def find_row_ranges(database: Path) -> dict[int, RowRange]:
    """Locate each run's contiguous rowid block with exponential + binary search.

    Every probe is "first row with rowid >= x", a B-tree seek on the table itself, so
    the whole walk costs O(runs x log rows) page reads instead of a full scan.
    """
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:

        def first_at_or_after(rowid: int) -> tuple[int, int] | None:
            row = connection.execute(
                "SELECT rowid, run_id FROM request_response_metrics "
                "WHERE rowid >= ? ORDER BY rowid LIMIT 1",
                (rowid,),
            ).fetchone()
            return None if row is None else (int(row[0]), int(row[1]))

        ranges: dict[int, RowRange] = {}
        current = first_at_or_after(-(2**63))
        while current is not None:
            first, run_id = current
            if run_id in ranges:
                raise RowLayoutError(
                    f"Requests of run {run_id} are split over several rowid blocks; "
                    f"re-run with --create-index (builds an index on run_id instead)")
            # Exponential search: good = last rowid known to belong to the run,
            # bad = rowid known to be past it.
            good, step = first, 1
            while True:
                probe = first_at_or_after(good + step)
                if probe is None:
                    bad = good + step
                    break
                if probe[1] != run_id:
                    bad = probe[0]
                    break
                good, step = probe[0], step * 2
            # Binary search for the last rowid of the run in (good, bad).
            while bad - good > 1:
                middle = (good + bad) // 2
                probe = first_at_or_after(middle)
                if probe is None or probe[0] >= bad:
                    bad = middle
                elif probe[1] == run_id:
                    good = probe[0]
                else:
                    bad = probe[0]
            ranges[run_id] = (first, good)
            current = first_at_or_after(good + 1)
    return ranges


def parse_experiment_name(name: str) -> tuple[str, str]:
    for model in MODELS:
        prefix = f"{model}-"
        if name.startswith(prefix):
            return model, name[len(prefix):]
    raise ValueError(f"Cannot parse concurrency model from experiment name {name!r}")


def load_runs(database: Path) -> list[RunInfo]:
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        rows = connection.execute(
            "SELECT id, start_time, end_time, name, concurrency_model, "
            "concurrency_primitive, latency, n_cores, rps FROM runs ORDER BY start_time"
        ).fetchall()
    runs: list[RunInfo] = []
    for run_id, start, end, name, db_model, db_primitive, latency, n_cores, rps in rows:
        try:
            model, primitive = parse_experiment_name(str(name))
        except ValueError:
            model, primitive = str(db_model), str(db_primitive)
            print(f"[WARNING] Run {run_id}: using runs.concurrency_model/primitive "
                  f"({model}, {primitive}) for unrecognised name {name!r}")
        runs.append(RunInfo(int(run_id), int(start), int(end), str(name), model, primitive,
                            int(latency), int(n_cores), int(rps)))
    return runs


# ============================================================================
# Per-run extraction (runs inside worker processes)
# ============================================================================

_WORKER_CONNECTION: sqlite3.Connection | None = None
_WORKER_DATABASE: Path | None = None

REQUEST_DTYPE: Final = np.dtype(
    [("start", np.int64), ("startup", np.int64), ("response", np.int64), ("method", np.int16)]
)


def worker_connection(database: Path) -> sqlite3.Connection:
    global _WORKER_CONNECTION, _WORKER_DATABASE
    if _WORKER_CONNECTION is None or _WORKER_DATABASE != database:
        _WORKER_CONNECTION = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        _WORKER_CONNECTION.execute("PRAGMA cache_size = -65536")  # 64 MiB page cache
        _WORKER_DATABASE = database
    return _WORKER_CONNECTION


@dataclass(slots=True)
class RequestArrays:
    start: I64Array
    startup: I64Array
    response: I64Array
    method: npt.NDArray[np.int16]
    method_names: list[str]


def load_requests(
    connection: sqlite3.Connection, run_id: int, row_range: RowRange | None
) -> RequestArrays:
    """Read one run, by rowid range (no index needed) or by run_id (index required)."""
    if row_range is not None:
        cursor = connection.execute(
            "SELECT run_id, start_time, thread_startup_latency, response_time, method "
            "FROM request_response_metrics WHERE rowid BETWEEN ? AND ?",
            row_range,
        )
    else:
        cursor = connection.execute(
            "SELECT run_id, start_time, thread_startup_latency, response_time, method "
            "FROM request_response_metrics WHERE run_id = ?",
            (run_id,),
        )
    cursor.arraysize = 65_536
    codes: dict[str, int] = {}
    foreign_rows = 0

    def encoded() -> Iterator[tuple[int, int, int, int]]:
        nonlocal foreign_rows
        while batch := cursor.fetchmany():
            for row_run_id, start, startup, response, method in batch:
                if row_run_id != run_id:
                    foreign_rows += 1
                    continue
                code = codes.get(method)
                if code is None:
                    code = codes[method] = len(codes)
                yield start, startup, response, code

    rows = np.fromiter(encoded(), dtype=REQUEST_DTYPE)
    if foreign_rows:
        raise RowLayoutError(
            f"{foreign_rows} rows of other runs inside the rowid block of run {run_id}; "
            f"re-run with --create-index")
    names = [""] * len(codes)
    for name, code in codes.items():
        names[code] = str(name)
    return RequestArrays(
        start=rows["start"].copy(),
        startup=rows["startup"].copy(),
        response=rows["response"].copy(),
        method=rows["method"].copy(),
        method_names=names,
    )


@dataclass(slots=True)
class PowerSamples:
    seconds: F64Array  # relative to run start (epoch alignment) or first sample
    cpu_usage: F64Array
    power_w: F64Array


def parse_power_timestamp(value: str) -> float:
    """PowerJoular 2 writes Unix seconds; fall back to ISO dates for older versions."""
    try:
        return float(value)
    except ValueError:
        return datetime.fromisoformat(value).timestamp()


def load_power(
    connection: sqlite3.Connection, table: str, run_id: int, origin_epoch_s: float | None
) -> PowerSamples | None:
    if not table_exists(connection, table):
        return None
    rows = connection.execute(
        f"SELECT timestamp, cpu_usage, cpu_power FROM {table} WHERE run_id = ? ORDER BY rowid",
        (run_id,),
    ).fetchall()
    if not rows:
        return None
    timestamps = np.array([parse_power_timestamp(str(row[0])) for row in rows], dtype=np.float64)
    origin = origin_epoch_s if origin_epoch_s is not None else float(timestamps[0])
    return PowerSamples(
        seconds=timestamps - origin,
        cpu_usage=np.array([float(row[1]) for row in rows], dtype=np.float64),
        power_w=np.array([float(row[2]) for row in rows], dtype=np.float64),
    )


# TTV-4: memory timestamps have 1 s resolution (2 samples share each second).
def hora_to_seconds(horas: Sequence[str], origin_epoch_s: float | None, tz: ZoneInfo) -> F64Array:
    """Turn HH:MM:SS wall-clock strings (from `date` in the run script) into seconds.

    With an epoch origin, each sample is placed on the run's local date (choosing the
    day closest to the run start) and midnight roll-overs are followed. Without one,
    seconds are counted from the first sample.
    """
    if not horas:
        return np.empty(0, dtype=np.float64)
    clock = [dtime.fromisoformat(hora) for hora in horas]
    if origin_epoch_s is None:
        day_seconds = np.array(
            [c.hour * 3600 + c.minute * 60 + c.second for c in clock], dtype=np.float64
        )
        relative: F64Array = np.mod(day_seconds - day_seconds[0], 86_400.0)
        return relative

    origin = datetime.fromtimestamp(origin_epoch_s, tz)
    first = datetime.combine(origin.date(), clock[0], tz)
    if first - origin > timedelta(hours=12):
        first -= timedelta(days=1)
    elif origin - first > timedelta(hours=12):
        first += timedelta(days=1)
    moments = [first]
    for c in clock[1:]:
        candidate = datetime.combine(moments[-1].date(), c, tz)
        if candidate < moments[-1] - timedelta(minutes=1):
            candidate += timedelta(days=1)
        moments.append(candidate)
    return np.array([m.timestamp() - origin_epoch_s for m in moments], dtype=np.float64)


def load_memory(
    connection: sqlite3.Connection, run_id: int, origin_epoch_s: float | None, tz: ZoneInfo
) -> tuple[F64Array, F64Array] | None:
    if not table_exists(connection, "memory_consumption"):
        return None
    rows = connection.execute(
        "SELECT hora, rss_kb FROM memory_consumption WHERE run_id = ? ORDER BY rowid", (run_id,)
    ).fetchall()
    if not rows:
        return None
    seconds = hora_to_seconds([str(row[0]) for row in rows], origin_epoch_s, tz)
    rss_mib = np.array([float(row[1]) for row in rows], dtype=np.float64) / KIB_PER_MIB
    return seconds, rss_mib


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


# ============================================================================
# Cache and orchestration
# ============================================================================


def load_cache(path: Path, settings: AnalysisSettings) -> dict[int, RunResult]:
    if not path.is_file():
        return {}
    try:
        with path.open("rb") as handle:
            payload = pickle.load(handle)
    except (AttributeError, TypeError, pickle.UnpicklingError):
        print(f"[INFO] Cache {path} was written by an older version; recomputing")
        return {}
    if not isinstance(payload, dict) or payload.get("fingerprint") != settings.fingerprint():
        print(f"[INFO] Cache {path} was built with other settings; recomputing")
        return {}
    results = payload.get("results", {})
    assert isinstance(results, dict)
    return results


def save_cache(path: Path, settings: AnalysisSettings, results: Mapping[int, RunResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("wb") as handle:
        pickle.dump({"fingerprint": settings.fingerprint(), "results": dict(results)}, handle,
                    protocol=pickle.HIGHEST_PROTOCOL)
    temporary.replace(path)


def analyse_all_runs(
    database: Path, runs: Sequence[RunInfo], settings: AnalysisSettings, cache_path: Path,
    jobs: int, row_ranges: Mapping[int, RowRange] | None,
) -> list[RunResult]:
    """row_ranges None: read by run_id through the index; otherwise by rowid block."""
    results = load_cache(cache_path, settings)
    pending = [run for run in runs if run.run_id not in results]
    if results:
        print(f"[INFO] {len(runs) - len(pending)} runs reused from {cache_path}")
    if pending:
        print(f"[INFO] Analysing {len(pending)} runs with {jobs} worker process(es)")
        started = time.monotonic()
        done_since_save = 0
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(analyse_run_task, database, run, settings,
                            None if row_ranges is None else row_ranges.get(run.run_id, (1, 0))): run
                for run in pending
            }
            for done, future in enumerate(as_completed(futures), start=1):
                run = futures[future]
                try:
                    results[run.run_id] = future.result()
                except RowLayoutError:
                    raise
                except Exception as error:  # keep going; one broken run must not kill hours of work
                    print(f"[ERROR] Run {run.run_id} ({run.name}): {error!r}", file=sys.stderr)
                    continue
                done_since_save += 1
                elapsed = time.monotonic() - started
                eta = elapsed / done * (len(pending) - done)
                print(f"\r[INFO] {done}/{len(pending)} runs, elapsed {elapsed:.0f}s, "
                      f"eta {eta:.0f}s   ", end="", flush=True)
                if done_since_save >= 50:
                    save_cache(cache_path, settings, results)
                    done_since_save = 0
        print()
        save_cache(cache_path, settings, results)
    wanted = {run.run_id for run in runs}
    return [result for run_id, result in results.items() if run_id in wanted]


# ============================================================================
# Statistics
# ============================================================================


def summarise(values: Sequence[float]) -> SummaryStats:
    array = np.asarray([v for v in values if math.isfinite(v)], dtype=np.float64)
    n = int(array.size)
    if n == 0:
        nan = math.nan
        return SummaryStats(0, nan, nan, nan, nan, nan, nan, nan)
    mean = float(array.mean())
    std = float(array.std(ddof=1)) if n > 1 else math.nan
    if n > 1 and std > 0:
        half_width = float(stats.t.ppf(0.975, n - 1)) * std / math.sqrt(n)
    elif n > 1:
        half_width = 0.0
    else:
        half_width = math.nan
    return SummaryStats(n, mean, std, mean - half_width, mean + half_width,
                        float(np.median(array)), float(array.min()), float(array.max()))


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


@dataclass(frozen=True, slots=True)
class Comparison:
    factor: str
    context: str
    group_a: str
    group_b: str
    metric: str
    n_a: int
    n_b: int
    median_a: float
    median_b: float
    mean_a: float
    mean_b: float
    relative_difference: float  # (median_b - median_a) / median_a
    u_statistic: float
    p_value: float
    a12: float  # P(value_a > value_b) + 0.5 P(tie)


def compare_samples(
    factor: str, context: str, group_a: str, group_b: str, metric: str,
    a_values: Sequence[float], b_values: Sequence[float],
) -> Comparison | None:
    a = np.asarray([v for v in a_values if math.isfinite(v)], dtype=np.float64)
    b = np.asarray([v for v in b_values if math.isfinite(v)], dtype=np.float64)
    if a.size < 3 or b.size < 3:
        return None
    median_a, median_b = float(np.median(a)), float(np.median(b))
    if np.all(a == a[0]) and np.all(b == a[0]):
        u, p = a.size * b.size / 2.0, 1.0
    else:
        test = stats.mannwhitneyu(a, b, alternative="two-sided", method="auto")
        u, p = float(test.statistic), float(test.pvalue)
    relative = (median_b - median_a) / median_a if median_a != 0 else math.nan
    return Comparison(factor, context, group_a, group_b, metric, int(a.size), int(b.size),
                      median_a, median_b, float(a.mean()), float(b.mean()), relative, u, p,
                      u / (a.size * b.size))


def pairwise_comparisons(results: Sequence[RunResult], warmup: int) -> list[Comparison]:
    """Model vs model (primitive fixed) and primitive vs primitive (model fixed)."""
    by_config: dict[ConfigKey, list[RunResult]] = defaultdict(list)
    for result in results:
        by_config[result.run.config].append(result)

    def values(config: ConfigKey, metric: str) -> list[float]:
        return [r.variants[warmup].scalars[metric] for r in by_config.get(config, [])]

    comparisons: list[Comparison] = []
    configs = sorted(by_config)
    contexts = sorted({(c.latency_ms, c.rps, c.n_cores) for c in configs})
    primitives = [p for p in PRIMITIVES if any(c.primitive == p for c in configs)]
    primitives += sorted({c.primitive for c in configs} - set(primitives))
    models = [m for m in MODELS if any(c.model == m for c in configs)]
    compared = [metric.key for metric in METRICS if metric.compare]
    if "achieved_rps" not in compared:
        compared.append("achieved_rps")
    for latency, rps, cores in contexts:
        base = f"latency={latency}ms rps={rps} cores={cores}"
        for metric in compared:
            for primitive in primitives:
                for i, model_a in enumerate(models):
                    for model_b in models[i + 1:]:
                        comparison = compare_samples(
                            "model", f"{base} primitive={primitive}", model_a, model_b, metric,
                            values(ConfigKey(model_a, primitive, latency, rps, cores), metric),
                            values(ConfigKey(model_b, primitive, latency, rps, cores), metric))
                        if comparison:
                            comparisons.append(comparison)
            for model in models:
                for i, primitive_a in enumerate(primitives):
                    for primitive_b in primitives[i + 1:]:
                        comparison = compare_samples(
                            "primitive", f"{base} model={model}", primitive_a, primitive_b, metric,
                            values(ConfigKey(model, primitive_a, latency, rps, cores), metric),
                            values(ConfigKey(model, primitive_b, latency, rps, cores), metric))
                        if comparison:
                            comparisons.append(comparison)
    return comparisons


def comparison_rows(comparisons: Sequence[Comparison]) -> list[dict[str, object]]:
    """Holm correction within each (factor, metric) family."""
    families: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, comparison in enumerate(comparisons):
        families[(comparison.factor, comparison.metric)].append(index)
    adjusted = [math.nan] * len(comparisons)
    for members in families.values():
        for index, p in zip(members, holm_adjust([comparisons[i].p_value for i in members]),
                            strict=True):
            adjusted[index] = p
    rows: list[dict[str, object]] = []
    for comparison, p_holm in zip(comparisons, adjusted, strict=True):
        metric = METRIC_BY_KEY[comparison.metric]
        rows.append({
            "factor": comparison.factor,
            "context": comparison.context,
            "metric": comparison.metric,
            "unit": metric.unit,
            "better": metric.better,
            "group_a": comparison.group_a,
            "group_b": comparison.group_b,
            "n_a": comparison.n_a,
            "n_b": comparison.n_b,
            "median_a": comparison.median_a,
            "median_b": comparison.median_b,
            "mean_a": comparison.mean_a,
            "mean_b": comparison.mean_b,
            "relative_difference_b_vs_a": comparison.relative_difference,
            "mann_whitney_u": comparison.u_statistic,
            "p_value": comparison.p_value,
            "p_holm": p_holm,
            "significant_0.05": bool(math.isfinite(p_holm) and p_holm < 0.05),
            "a12_p_a_greater_b": comparison.a12,
            "effect_magnitude": vargha_delaney_magnitude(comparison.a12),
        })
    return rows


# ============================================================================
# CSV output
# ============================================================================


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
                "metric": metric.key, "unit": metric.unit, "n_runs": s.n, "mean": s.mean,
                "std": s.std, "ci95_low": s.ci95_low, "ci95_high": s.ci95_high,
                "median": s.median, "min": s.minimum, "max": s.maximum,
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
            "response_p50_ms_mean": p50.mean, "response_p50_ms_ci95_low": p50.ci95_low,
            "response_p50_ms_ci95_high": p50.ci95_high, "response_p50_ms_median": p50.median,
            "response_p99_ms_mean": p99.mean, "response_p99_ms_ci95_low": p99.ci95_low,
            "response_p99_ms_ci95_high": p99.ci95_high, "response_p99_ms_median": p99.median,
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


# ============================================================================
# Figures
# ============================================================================


def configure_matplotlib() -> None:
    plt.rcParams.update({
        "svg.fonttype": "none",  # keep text as text in the SVG
        "font.family": "sans-serif",
        "font.size": 8,
        "axes.titlesize": 8,
        "axes.labelsize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.edgecolor": TEXT_SECONDARY,
        "axes.labelcolor": TEXT_PRIMARY,
        "text.color": TEXT_PRIMARY,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID_COLOR,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "lines.linewidth": 1.5,
    })


def primitive_color(primitive: str) -> str:
    return PRIMITIVE_COLORS.get(primitive, FALLBACK_COLOR)


def ordered_experiments(configs: Sequence[ConfigKey]) -> list[tuple[str, str]]:
    present = {(c.model, c.primitive) for c in configs}
    ordered = [(m, p) for m in MODELS for p in PRIMITIVES if (m, p) in present]
    return ordered + sorted(present - set(ordered))


def experiment_legend_handles(experiments: Sequence[tuple[str, str]], kind: str) -> list[Patch | Line2D]:
    handles: list[Patch | Line2D] = []
    for model, primitive in experiments:
        color = primitive_color(primitive)
        label = f"{model} / {primitive}"
        hollow = model != MODELS[0]
        if kind == "bar":
            handles.append(Patch(facecolor=SURFACE if hollow else color, edgecolor=color,
                                 hatch="////" if hollow else None, label=label))
        elif kind == "dot":
            handles.append(Line2D([], [], color=color, marker="s" if hollow else "o",
                                  markerfacecolor=SURFACE if hollow else color, linestyle="none",
                                  markersize=6, label=label))
        else:
            handles.append(Line2D([], [], color=color, linestyle="--" if hollow else "-",
                                  label=label))
    return handles


def add_figure_legend(figure: Figure, experiments: Sequence[tuple[str, str]], kind: str) -> None:
    figure.legend(handles=experiment_legend_handles(experiments, kind), loc="upper center",
                  ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.0))


def save_figure(figure: Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, format="svg", bbox_inches="tight")
    plt.close(figure)


def plain_log_axis(ax: Axes, axis: Literal["x", "y"]) -> None:
    """Log scale labelled 0.01, 0.02, 0.05, 0.1 ... instead of powers of ten."""
    target = ax.yaxis if axis == "y" else ax.xaxis
    low, high = ax.get_ylim() if axis == "y" else ax.get_xlim()
    if low > 0 and high / low < 20.0:
        # Less than ~one decade visible: evenly spaced ticks read better.
        target.set_major_locator(MaxNLocator(nbins=5))
    else:
        target.set_major_locator(LogLocator(base=10.0, subs=(1.0, 2.0, 5.0)))
    target.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    target.set_minor_formatter(NullFormatter())


def axis_label(metric: MetricSpec) -> str:
    return f"{metric.label} ({metric.unit})"


def plot_config_metric(
    summaries: Summaries, metric: MetricSpec, path: Path, n_cores: int, note: str,
) -> None:
    """One panel per mocked latency; x = target rps; mean +/- 95% CI per experiment.

    Linear metrics are bars from zero; log-scaled metrics (latencies) are dots.
    """
    configs = [c for c in summaries if c.n_cores == n_cores]
    if not configs:
        return
    latencies = sorted({c.latency_ms for c in configs})
    rps_values = sorted({c.rps for c in configs})
    experiments = ordered_experiments(configs)
    kind = "dot" if metric.log_scale else "bar"
    figure, axes = plt.subplots(1, len(latencies), figsize=(2.6 * len(latencies) + 0.4, 2.8),
                                sharey=True, squeeze=False)
    slot = 0.84 / len(experiments)
    drew_anything = False
    for ax, latency in zip(axes[0], latencies, strict=True):
        for index, (model, primitive) in enumerate(experiments):
            color = primitive_color(primitive)
            hollow = model != MODELS[0]
            offset = -0.42 + slot * (index + 0.5)
            for position, rps in enumerate(rps_values):
                s = summaries.get(ConfigKey(model, primitive, latency, rps, n_cores), {}).get(metric.key)
                if s is None or s.n == 0 or not math.isfinite(s.mean):
                    continue
                if metric.log_scale and s.mean <= 0:
                    continue
                drew_anything = True
                x = position + offset
                lower = s.mean - s.ci95_low if math.isfinite(s.ci95_low) else 0.0
                upper = s.ci95_high - s.mean if math.isfinite(s.ci95_high) else 0.0
                if metric.log_scale:
                    lower = min(lower, s.mean * 0.999)
                if kind == "bar":
                    ax.bar(x, s.mean, width=slot * 0.86, color=SURFACE if hollow else color,
                           edgecolor=color, hatch="////" if hollow else None, linewidth=0.8)
                    ax.errorbar(x, s.mean, yerr=[[lower], [upper]], color=TEXT_PRIMARY,
                                linewidth=0.8, capsize=1.5)
                else:
                    ax.errorbar(x, s.mean, yerr=[[lower], [upper]], color=color, linewidth=1.0,
                                capsize=1.5, marker="s" if hollow else "o", markersize=4.5,
                                markerfacecolor=SURFACE if hollow else color,
                                markeredgecolor=color)
        ax.set_xticks(range(len(rps_values)), [f"{rps:,}" for rps in rps_values])
        ax.set_xlim(-0.55, len(rps_values) - 0.45)
        ax.set_title(f"mocked latency {latency} ms")
        ax.set_xlabel("target rate (req/s)")
        for boundary in range(1, len(rps_values)):
            ax.axvline(boundary - 0.5, color=GRID_COLOR, linewidth=0.8)
        if metric.log_scale:
            ax.set_yscale("log")
            plain_log_axis(ax, "y")
        if metric.key in ("throughput_ratio", "scheduled_ratio"):
            ax.axhline(1.0, color=TEXT_SECONDARY, linewidth=0.8, linestyle=":")
    if not drew_anything:
        plt.close(figure)
        return
    axes[0][0].set_ylabel(axis_label(metric))
    add_figure_legend(figure, experiments, kind)
    figure.text(0.5, -0.04, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.86))
    save_figure(figure, path)


def grid_axes(latencies: Sequence[int], rps_values: Sequence[int], width_per: float = 2.4,
              height_per: float = 1.9, sharey: bool | Literal["row"] = "row",
              sharex: bool = True) -> tuple[Figure, npt.NDArray[np.object_]]:
    figure, axes = plt.subplots(len(latencies), len(rps_values),
                                figsize=(width_per * len(rps_values) + 0.4,
                                         height_per * len(latencies) + 0.6),
                                sharex=sharex, sharey=sharey, squeeze=False)
    for row, latency in enumerate(latencies):
        for column, rps in enumerate(rps_values):
            ax: Axes = axes[row][column]
            ax.set_title(f"{latency} ms, {rps:,} req/s")
    return figure, axes


def plot_latency_ecdf(
    results: Sequence[RunResult], warmup: int, which: Literal["startup", "response"],
    path: Path, n_cores: int, note: str,
) -> None:
    pooled: dict[ConfigKey, I64Array] = {}
    for result in results:
        if result.run.n_cores != n_cores:
            continue
        variant = result.variants[warmup]
        histogram = variant.startup_histogram if which == "startup" else variant.response_histogram
        config = result.run.config
        pooled[config] = pooled[config] + histogram if config in pooled else histogram.copy()
    if not pooled:
        return
    configs = list(pooled)
    latencies = sorted({c.latency_ms for c in configs})
    rps_values = sorted({c.rps for c in configs})
    experiments = ordered_experiments(configs)
    upper_edges_ms = HISTOGRAM_EDGES_NS[1:] / NS_PER_MS
    figure, axes = grid_axes(latencies, rps_values, sharey=True, sharex=False)
    for row, latency in enumerate(latencies):
        for column, rps in enumerate(rps_values):
            ax: Axes = axes[row][column]
            for model, primitive in experiments:
                counts = pooled.get(ConfigKey(model, primitive, latency, rps, n_cores))
                if counts is None or counts.sum() == 0:
                    continue
                cdf = np.cumsum(counts) / counts.sum()
                nonzero = np.nonzero(counts)[0]
                lo, hi = max(int(nonzero[0]) - 1, 0), min(int(nonzero[-1]) + 2, cdf.size)
                ax.step(upper_edges_ms[lo:hi], cdf[lo:hi], where="post",
                        color=primitive_color(primitive),
                        linestyle="--" if model != MODELS[0] else "-", linewidth=1.2)
            ax.set_xscale("log")
            plain_log_axis(ax, "x")
            ax.set_ylim(0.0, 1.02)
            ax.grid(True, axis="both")
            if row == len(latencies) - 1:
                ax.set_xlabel(f"{which} latency (ms)" if which == "startup" else "response time (ms)")
            if column == 0:
                ax.set_ylabel("fraction of requests")
    add_figure_legend(figure, experiments, "line")
    figure.text(0.5, -0.01, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.93))
    save_figure(figure, path)


def plot_methods(rows: Sequence[Mapping[str, object]], path: Path, n_cores: int, note: str,
                 statistic: Literal["p50", "p99"]) -> None:
    selected = [r for r in rows if r["n_cores"] == n_cores]
    if not selected:
        return
    configs = [ConfigKey(str(r["model"]), str(r["primitive"]), int(str(r["latency_ms"])),
                         int(str(r["rps"])), n_cores) for r in selected]
    latencies = sorted({c.latency_ms for c in configs})
    rps_values = sorted({c.rps for c in configs})
    methods = sorted({str(r["method"]) for r in selected})
    experiments = ordered_experiments(configs)
    lookup = {(c, str(r["method"])): r for c, r in zip(configs, selected, strict=True)}
    figure, axes = grid_axes(latencies, rps_values, sharey="row", sharex=True)
    slot = 0.84 / len(experiments)
    for row, latency in enumerate(latencies):
        for column, rps in enumerate(rps_values):
            ax: Axes = axes[row][column]
            for index, (model, primitive) in enumerate(experiments):
                color = primitive_color(primitive)
                hollow = model != MODELS[0]
                for position, method in enumerate(methods):
                    entry = lookup.get((ConfigKey(model, primitive, latency, rps, n_cores), method))
                    if entry is None:
                        continue
                    mean = entry[f"response_{statistic}_ms_mean"]
                    low = entry[f"response_{statistic}_ms_ci95_low"]
                    high = entry[f"response_{statistic}_ms_ci95_high"]
                    assert isinstance(mean, float) and isinstance(low, float) and isinstance(high, float)
                    if not math.isfinite(mean) or mean <= 0:
                        continue
                    lower = min(mean - low, mean * 0.999) if math.isfinite(low) else 0.0
                    upper = high - mean if math.isfinite(high) else 0.0
                    ax.errorbar(position - 0.42 + slot * (index + 0.5), mean,
                                yerr=[[lower], [upper]], color=color, linewidth=1.0, capsize=1.5,
                                marker="s" if hollow else "o", markersize=4,
                                markerfacecolor=SURFACE if hollow else color, markeredgecolor=color)
            ax.set_yscale("log")
            plain_log_axis(ax, "y")
            ax.set_xticks(range(len(methods)), methods)
            for boundary in range(1, len(methods)):
                ax.axvline(boundary - 0.5, color=GRID_COLOR, linewidth=0.8)
            if column == 0:
                ax.set_ylabel(f"response {statistic} (ms)")
    add_figure_legend(figure, experiments, "dot")
    figure.text(0.5, -0.01, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.93))
    save_figure(figure, path)


# ============================================================================
# Report assembly
# ============================================================================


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

    comparisons = comparison_rows(pairwise_comparisons(results, warmup))
    write_csv(tables / "comparisons.csv", comparisons)
    write_csv(tables / "rq2_fork_join_vs_master_worker.csv",
              [r for r in comparisons if r["factor"] == "model" and r["metric"] in RQ2_METRICS])
    write_csv(tables / "rq3_virtual_threads_vs_coroutines.csv",
              [r for r in comparisons if r["factor"] == "primitive"
               and {r["group_a"], r["group_b"]} == {"virtual-threads", "coroutines"}
               and r["metric"] in RQ3_METRICS])

    window = f"first {warmup} requests of each run dropped"
    interval = "Mean of per-run values with 95% t-confidence interval"
    latency_note = f"{interval}; {window}."
    throughput_note = f"{interval}; all requests of the run."
    monitor_note = f"{interval}; whole monitoring recording, JVM start-up included."

    def note_for(key: str) -> str:
        if key.startswith(MONITOR_METRIC_PREFIXES):
            return monitor_note
        return latency_note if key.startswith(LATENCY_METRIC_PREFIXES) else throughput_note

    for n_cores in sorted({c.n_cores for c in summaries}):
        suffix = "" if len({c.n_cores for c in summaries}) == 1 else f"-{n_cores}cores"
        for key in FIGURE_METRICS:
            plot_config_metric(summaries, METRIC_BY_KEY[key], figures / f"{key}{suffix}.svg",
                               n_cores, note_for(key))
        ecdf_note = f"Requests pooled over all runs of a configuration; {window}."
        plot_latency_ecdf(results, warmup, "startup", figures / f"ecdf_startup{suffix}.svg",
                          n_cores, ecdf_note)
        plot_latency_ecdf(results, warmup, "response", figures / f"ecdf_response{suffix}.svg",
                          n_cores, ecdf_note)
        for statistic in ("p50", "p99"):
            plot_methods(methods, figures / f"methods_response_{statistic}{suffix}.svg", n_cores,
                         latency_note, statistic)


# ============================================================================
# Entry point
# ============================================================================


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


def main() -> None:
    args = parse_args()
    database: Path = args.database
    if not database.is_file():
        raise SystemExit(f"Database not found: {database}")
    warmups = tuple(sorted(set(args.warmup_requests)))
    if not warmups or warmups[0] <= 0:
        raise SystemExit("--warmup-requests needs at least one value, each greater than zero")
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
        results = analyse_all_runs(database, runs, settings, cache, max(1, args.jobs), row_ranges)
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