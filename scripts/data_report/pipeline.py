"""Analyse all runs in a process pool and cache the per-run results on disk.
"""

from __future__ import annotations

import pickle
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import as_completed, ProcessPoolExecutor
from pathlib import Path

from .model import AnalysisSettings, RowRange, RunInfo, RunResult
from .database import RowLayoutError
from .analysis import analyse_run_task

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
