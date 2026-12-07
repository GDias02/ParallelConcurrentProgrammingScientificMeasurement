"""Data model shared by every module: array aliases, unit constants and the dataclasses
that describe a run, its per-run results and the per-configuration summaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Literal, TypeAlias

import numpy as np
import numpy.typing as npt

F64Array: TypeAlias = npt.NDArray[np.float64]
I64Array: TypeAlias = npt.NDArray[np.int64]


# Bump whenever RunResult or how it is computed changes: old caches are then recomputed.
CACHE_VERSION: Final = 4
NS_PER_S: Final = 1_000_000_000
NS_PER_MS: Final = 1_000_000
KIB_PER_MIB: Final = 1024.0

# Log-spaced latency histogram edges: 100 ns .. 100 s, 40 bins per decade.
HISTOGRAM_EDGES_NS: Final[F64Array] = np.logspace(2.0, 11.0, 9 * 40 + 1)

MODELS: Final = ("fork-join", "master-worker")
PRIMITIVES: Final = ("threads", "virtual-threads", "coroutines")

RowRange: TypeAlias = tuple[int, int]  # first and last rowid of a run's requests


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
    median: float
    q1: float
    q3: float
    median_ci95_low: float  # distribution-free (order statistics); NaN below 6 runs
    median_ci95_high: float
    minimum: float
    maximum: float


Summaries: TypeAlias = dict[ConfigKey, dict[str, SummaryStats]]
