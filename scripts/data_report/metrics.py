"""Catalogue of the per-run metrics: label, unit, which direction is better, which ones
are compared statistically and which ones get a figure. Edit this file to add a metric
to the tables or figures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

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
    MetricSpec("system_energy_j", "System CPU energy", "J", "lower", True),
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

@dataclass(frozen=True, slots=True)
class ResearchQuestion:
    key: str
    slug: str  # name of the question's ranking table
    text: str
    first: Literal["lowest", "highest"]  # which end of the ranking answers the question
    metrics: tuple[str, ...]  # the headline metric first


PAIR: Final = "concurrency-model + concurrency-primitive pair"
RESEARCH_QUESTIONS: Final[tuple[ResearchQuestion, ...]] = (
    ResearchQuestion("RQ1", "rq1_startup_latency",
                     f"What {PAIR} has the lowest start-up latency?", "lowest",
                     ("startup_p50_ms", "startup_p99_ms")),
    ResearchQuestion("RQ2", "rq2_memory",
                     f"What {PAIR} consumes the most memory?", "highest",
                     ("rss_mean_mib", "rss_peak_mib")),
    ResearchQuestion("RQ3", "rq3_energy",
                     f"What {PAIR} consumes the most energy?", "highest",
                     ("process_energy_j", "process_power_mean_w", "system_energy_j")),
)

# Extra figure of a question's headline metric for one workload alone:
# (question key, mocked latency in ms, target rate in req/s).
WORKLOAD_FIGURES: Final[tuple[tuple[str, int, int], ...]] = (("RQ1", 0, 1000),)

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
