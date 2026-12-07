"""Everything that touches SQLite: indexes, locating each run's block of rows, and loading
one run's requests, power samples and memory samples.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

import numpy as np
import numpy.typing as npt

from .model import F64Array, I64Array, KIB_PER_MIB, MODELS, RowRange, RunInfo

# Small tables (~100k rows): indexing them takes seconds.
INDEXES: Final[tuple[tuple[str, str, str], ...]] = (
    ("idx_power_metrics_run", "power_metrics", "run_id"),
    ("idx_process_power_metrics_run", "process_power_metrics", "run_id"),
    ("idx_memory_consumption_run", "memory_consumption", "run_id"),
)
# Large table: only with --create-index (full sort of the table, ~30-50 GB on disk).
REQUEST_INDEX: Final = ("idx_request_response_metrics_run", "request_response_metrics", "run_id")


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
