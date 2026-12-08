"""All matplotlib code: style, legends and the kinds of figure (box plots of one metric per
configuration, latency ECDFs, per-method response times, warm-up curves).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, Literal

import matplotlib

matplotlib.use("svg")  # must run before pyplot is imported

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import numpy.typing as npt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.transforms import offset_copy  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, MaxNLocator, NullFormatter  # noqa: E402

from .model import (
    ConfigKey,
    F64Array,
    HISTOGRAM_EDGES_NS,
    I64Array,
    MODELS,
    NS_PER_MS,
    PRIMITIVES,
    RunResult,
)
from .metrics import MetricSpec  # noqa: E402
from .summaries import group_name  # noqa: E402
from .warmup import ConfigWarmup, RateKey  # noqa: E402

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


def configure_matplotlib() -> None:
    plt.rcParams.update({
        "svg.fonttype": "none",  # keep text as text in the SVG
        "pdf.fonttype": 42,  # embed fonts as TrueType in the PDF, so text stays text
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
    """Write the SVG and, next to it, the same figure as a PDF (what LaTeX can include)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, format="svg", bbox_inches="tight")
    figure.savefig(path.with_suffix(".pdf"), format="pdf", bbox_inches="tight")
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


# A research question's answer per context: (latency_ms, rps, model/primitive pair) ->
# True for the first-ranked pair, False for a pair not significantly different from it.
AnswerMarks = Mapping[tuple[int, int, str], bool]


def plot_config_metric(
    results: Sequence[RunResult], warmup: int, metric: MetricSpec, path: Path, n_cores: int,
    note: str, answer: tuple[Literal["lowest", "highest"], AnswerMarks] | None = None,
) -> None:
    """One panel per mocked latency; x = target rps; one box of per-run values per experiment.

    Box: quartiles with the median as a line; whiskers: furthest run within 1.5 IQR of the
    box; circles: runs beyond that. With ``answer``, a triangle marks the pair that answers
    a research question in each context (filled), and the pairs tied with it (open).
    """
    values: dict[ConfigKey, list[float]] = {}
    for result in results:
        value = result.variants[warmup].scalars[metric.key]
        if result.run.n_cores != n_cores or not math.isfinite(value):
            continue
        if metric.log_scale and value <= 0:
            continue
        values.setdefault(result.run.config, []).append(value)
    if not values:
        return
    configs = list(values)
    latencies = sorted({c.latency_ms for c in configs})
    rps_values = sorted({c.rps for c in configs})
    experiments = ordered_experiments(configs)
    figure, axes = plt.subplots(1, len(latencies), figsize=(2.6 * len(latencies) + 0.4, 2.8),
                                sharey=True, squeeze=False)
    slot = 0.84 / len(experiments)
    for ax, latency in zip(axes[0], latencies, strict=True):
        for index, (model, primitive) in enumerate(experiments):
            color = primitive_color(primitive)
            hollow = model != MODELS[0]
            offset = -0.42 + slot * (index + 0.5)
            for position, rps in enumerate(rps_values):
                runs = values.get(ConfigKey(model, primitive, latency, rps, n_cores))
                if not runs:
                    continue
                ax.boxplot(
                    [runs], positions=[position + offset], widths=slot * 0.8, patch_artist=True,
                    manage_ticks=False,
                    boxprops={"facecolor": SURFACE if hollow else color, "edgecolor": color,
                              "hatch": "////" if hollow else None, "linewidth": 0.8},
                    medianprops={"color": TEXT_PRIMARY, "linewidth": 1.1},
                    whiskerprops={"color": color, "linewidth": 0.8},
                    capprops={"color": color, "linewidth": 0.8},
                    flierprops={"marker": "o", "markersize": 2.2, "markerfacecolor": "none",
                                "markeredgecolor": color, "markeredgewidth": 0.5})
                if answer is None:
                    continue
                first = answer[1].get((latency, rps, group_name(ConfigKey(model, primitive, latency, rps, n_cores))))
                if first is None:
                    continue
                # Triangle just outside the pair's runs, pointing at them.
                below = answer[0] == "lowest"
                ax.plot([position + offset], [min(runs) if below else max(runs)],
                        marker="^" if below else "v", markersize=4.5, clip_on=False, zorder=4,
                        markerfacecolor=TEXT_PRIMARY if first else SURFACE,
                        markeredgecolor=TEXT_PRIMARY, markeredgewidth=0.7,
                        transform=offset_copy(ax.transData, fig=figure, units="points",
                                              y=-6.0 if below else 6.0))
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
            # Every run reaches nearly the full rate; zoom in on 0.8 to 1 (the sliver
            # above 1 keeps the boxes that sit at 1 from being clipped).
            ax.set_ylim(0.8, 1.005)
    axes[0][0].set_ylabel(axis_label(metric))
    handles = experiment_legend_handles(experiments, "bar")
    top = 0.86
    if answer is not None:
        # Room for the triangles, which sit outside the data limits.
        axes[0][0].margins(y=0.16)
        marker = "^" if answer[0] == "lowest" else "v"
        handles += [
            Line2D([], [], linestyle="none", marker=marker, markersize=5,
                   markerfacecolor=TEXT_PRIMARY, markeredgecolor=TEXT_PRIMARY,
                   label=f"{answer[0]} median"),
            Line2D([], [], linestyle="none", marker=marker, markersize=5,
                   markerfacecolor=SURFACE, markeredgecolor=TEXT_PRIMARY,
                   label=f"not significantly different from the {answer[0]}"),
        ]
        top = 0.81
    figure.legend(handles=handles, loc="upper center", ncol=3, frameon=False,
                  bbox_to_anchor=(0.5, 1.0))
    figure.text(0.5, -0.04, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, top))
    save_figure(figure, path)


def plot_pairs(
    values: Mapping[tuple[str, str], npt.NDArray[np.float64]], ylabel: str, path: Path,
    note: str, answer: tuple[Literal["lowest", "highest"], Mapping[tuple[str, str], bool]],
    reference: float | None = None,
) -> None:
    """One box of per-run values per (model, primitive) pair, on a log scale.

    Used for a single workload (values in the metric's unit) and for all workloads combined
    (values relative to each workload's typical value, with ``reference`` = 1).
    """
    if not values:
        return
    present = list(values)
    models = [m for m in MODELS if any(model == m for model, _ in present)]
    models += sorted({model for model, _ in present} - set(models))
    primitives = [p for p in PRIMITIVES if any(primitive == p for _, primitive in present)]
    primitives += sorted({primitive for _, primitive in present} - set(primitives))
    below = answer[0] == "lowest"
    figure, ax = plt.subplots(figsize=(4.6, 3.3))
    slot = 0.8 / len(models)
    for position, primitive in enumerate(primitives):
        color = primitive_color(primitive)
        for index, model in enumerate(models):
            runs = values.get((model, primitive))
            if runs is None or runs.size == 0:
                continue
            hollow = model != MODELS[0]
            x = position - 0.4 + slot * (index + 0.5)
            ax.boxplot(
                [runs], positions=[x], widths=slot * 0.7, patch_artist=True, manage_ticks=False,
                boxprops={"facecolor": SURFACE if hollow else color, "edgecolor": color,
                          "hatch": "////" if hollow else None, "linewidth": 0.8},
                medianprops={"color": TEXT_PRIMARY, "linewidth": 1.1},
                whiskerprops={"color": color, "linewidth": 0.8},
                capprops={"color": color, "linewidth": 0.8},
                flierprops={"marker": "o", "markersize": 2.2, "markerfacecolor": "none",
                            "markeredgecolor": color, "markeredgewidth": 0.5})
            first = answer[1].get((model, primitive))
            if first is not None:
                ax.plot([x], [float(runs.min() if below else runs.max())],
                        marker="^" if below else "v", markersize=5, clip_on=False, zorder=4,
                        markerfacecolor=TEXT_PRIMARY if first else SURFACE,
                        markeredgecolor=TEXT_PRIMARY, markeredgewidth=0.7,
                        transform=offset_copy(ax.transData, fig=figure, units="points",
                                              y=-7.0 if below else 7.0))
    if reference is not None:
        ax.axhline(reference, color=TEXT_SECONDARY, linewidth=0.8, linestyle=":")
    ax.set_yscale("log")
    ax.margins(y=0.12)
    plain_log_axis(ax, "y")
    if reference is not None:
        # The values are ratios: label the ticks as multiples (0.5x, 1x, 2x).
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}\u00d7"))
    ax.set_xticks(range(len(primitives)), primitives)
    ax.set_xlim(-0.6, len(primitives) - 0.4)
    ax.set_ylabel(ylabel)
    marker = "^" if below else "v"
    handles: list[Patch | Line2D] = []
    for model in models:
        hollow = model != MODELS[0]
        handles.append(Patch(facecolor=TEXT_SECONDARY if not hollow else SURFACE,
                             edgecolor=TEXT_SECONDARY, hatch="////" if hollow else None,
                             label=model))
    handles += [
        Line2D([], [], linestyle="none", marker=marker, markersize=5,
               markerfacecolor=TEXT_PRIMARY, markeredgecolor=TEXT_PRIMARY,
               label=f"{answer[0]} median"),
        Line2D([], [], linestyle="none", marker=marker, markersize=5,
               markerfacecolor=SURFACE, markeredgecolor=TEXT_PRIMARY,
               label=f"not significantly different from the {answer[0]}"),
    ]
    figure.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
                  bbox_to_anchor=(0.5, 1.0))
    figure.text(0.5, -0.02, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.88))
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
                    median = entry[f"response_{statistic}_ms_median"]
                    low = entry[f"response_{statistic}_ms_median_ci95_low"]
                    high = entry[f"response_{statistic}_ms_median_ci95_high"]
                    assert (isinstance(median, float) and isinstance(low, float)
                            and isinstance(high, float))
                    if not math.isfinite(median) or median <= 0:
                        continue
                    lower = min(median - low, median * 0.999) if math.isfinite(low) else 0.0
                    upper = high - median if math.isfinite(high) else 0.0
                    ax.errorbar(position - 0.42 + slot * (index + 0.5), median,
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


def position_label(value: float) -> str:
    """1, 10, 100, 1k, 10k, 100k, 1M."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:g}M"
    return f"{value / 1_000:g}k" if value >= 1_000 else f"{value:g}"


def draw_warmup_panel(
    ax: Axes, curves: Sequence[tuple[str, str, F64Array]], edges: Sequence[int], run_length: int,
    candidates: Sequence[int], tolerance: float,
) -> None:
    """One panel of a warm-up figure. curves: model, primitive and the ratio to the steady
    level per bin as [bin, median q1 q3]."""
    ax.axhspan(1.0 - tolerance, 1.0 + tolerance, color=GRID_COLOR, linewidth=0, zorder=0)
    ax.axhline(1.0, color=TEXT_SECONDARY, linewidth=0.6, zorder=1)
    for model, primitive, ratio in curves:
        used = np.flatnonzero(np.isfinite(ratio[:, 0]))
        if used.size == 0:
            continue
        # One step per bin, from its first position to its last; 0 is drawn at 1.
        last = int(used[-1])
        x = np.array([max(edge, 1) for edge in edges[: last + 1]] + [run_length], float)
        y = np.vstack([ratio[: last + 1], ratio[last: last + 1]])
        color = primitive_color(primitive)
        ax.fill_between(x, y[:, 1], y[:, 2], step="post", color=color, alpha=0.15, linewidth=0)
        ax.step(x, y[:, 0], where="post", color=color, linewidth=1.2,
                linestyle="--" if model != MODELS[0] else "-")
    for candidate in candidates:
        if candidate < run_length:
            ax.axvline(candidate, color=TEXT_PRIMARY, linestyle=":", linewidth=0.8)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(1.0, run_length)
    ax.xaxis.set_major_locator(LogLocator(base=10.0))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: position_label(value)))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.yaxis.set_major_locator(LogLocator(base=10.0))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}\u00d7"))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.grid(True, axis="both")


def plot_warmup_curve(
    summaries: Sequence[ConfigWarmup], edges: Sequence[int], measure: int, statistic: int,
    candidates: Sequence[int], tolerance: float, duration_s: int, path: Path, n_cores: int,
    ylabel: str, note: str,
) -> None:
    """Latency against the request's position in the run, as a multiple of the steady level:
    one panel per mocked latency and target rate."""
    by_config = {s.config: s for s in summaries if s.config.n_cores == n_cores}
    if not by_config:
        return
    latencies = sorted({c.latency_ms for c in by_config})
    rps_values = sorted({c.rps for c in by_config})
    experiments = ordered_experiments(list(by_config))
    figure, axes = grid_axes(latencies, rps_values, sharey=True, sharex=False)
    for row, latency in enumerate(latencies):
        for column, rps in enumerate(rps_values):
            ax: Axes = axes[row][column]
            configs = [ConfigKey(model, primitive, latency, rps, n_cores)
                       for model, primitive in experiments]
            draw_warmup_panel(
                ax, [(c.model, c.primitive, by_config[c].bin_ratio[measure, :, statistic])
                     for c in configs if c in by_config],
                edges, rps * duration_s, candidates, tolerance)
            if row == len(latencies) - 1:
                ax.set_xlabel("position of the request in the run")
            if column == 0:
                ax.set_ylabel(ylabel)
    add_figure_legend(figure, experiments, "line")
    figure.text(0.5, -0.01, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.93))
    save_figure(figure, path)


def plot_warmup_curve_by_rate(
    ratios: Mapping[RateKey, F64Array], edges: Sequence[int], measure: int,
    statistics: Sequence[tuple[int, str]], candidates: Sequence[int], tolerance: float,
    duration_s: int, path: Path, n_cores: int, note: str,
) -> None:
    """The compact warm-up figure: mocked latencies pooled, one column per target rate and
    one row per statistic (its index among the bin statistics, and the row's label)."""
    keys = [key for key in ratios if key[3] == n_cores]
    if not keys:
        return
    rps_values = sorted({key[2] for key in keys})
    present = {(model, primitive) for model, primitive, _, _ in keys}
    experiments = [(m, p) for m in MODELS for p in PRIMITIVES if (m, p) in present]
    experiments += sorted(present - set(experiments))
    figure, axes = plt.subplots(len(statistics), len(rps_values),
                                figsize=(2.4 * len(rps_values) + 0.4, 1.5 * len(statistics) + 0.8),
                                sharex="col", sharey="row", squeeze=False)
    for row, (statistic, label) in enumerate(statistics):
        for column, rps in enumerate(rps_values):
            ax: Axes = axes[row][column]
            draw_warmup_panel(
                ax, [(model, primitive, ratios[model, primitive, rps, n_cores][measure, :, statistic])
                     for model, primitive in experiments if (model, primitive, rps, n_cores) in ratios],
                edges, rps * duration_s, candidates, tolerance)
            if row == 0:
                ax.set_title(f"{rps:,} req/s")
            if row == len(statistics) - 1:
                ax.set_xlabel("position of the request in the run")
            if column == 0:
                ax.set_ylabel(label)
    add_figure_legend(figure, experiments, "line")
    figure.text(0.5, -0.01, note, ha="center", va="top", fontsize=6.5, color=TEXT_SECONDARY)
    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.9))
    save_figure(figure, path)
