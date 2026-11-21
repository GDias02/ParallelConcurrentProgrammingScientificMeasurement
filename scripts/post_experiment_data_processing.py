import argparse
import os
import sqlite3
from pathlib import Path

NANOSECONDS_PER_SECOND = 1_000_000_000


def clean_data(source_database: Path, duration_seconds: int) -> int:
    with sqlite3.connect(source_database) as connection:
        run = connection.execute(
            "SELECT id, start_time FROM runs ORDER BY start_time DESC LIMIT 1"
        ).fetchone()
        if run is None:
            raise RuntimeError(f"No run found in {source_database}")

        run_id, run_start_time = run
        end_time = run_start_time + duration_seconds * NANOSECONDS_PER_SECOND
        connection.execute(
            """
            DELETE FROM request_response_metrics
            WHERE run_id = ? AND start_time > ?
            """,
            (run_id, end_time),
        )
        connection.commit()
        return run_id


def transfer_data(
    source_database: Path,
    output_database: Path,
    run_id: int,
) -> None:
    with sqlite3.connect(source_database) as source:
        runs = source.execute(
            "SELECT * FROM runs WHERE id = ?", (run_id,)
        ).fetchall()
        metrics = source.execute(
            "SELECT * FROM request_response_metrics WHERE run_id = ?", (run_id,)
        ).fetchall()

    with sqlite3.connect(output_database) as output:
        output.executemany(
            """
            INSERT INTO runs (
                id, start_time, end_time, name, concurrency_primitive,
                concurrency_model, latency, n_cores, rps
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                start_time = excluded.start_time,
                end_time = excluded.end_time,
                name = excluded.name,
                concurrency_primitive = excluded.concurrency_primitive,
                concurrency_model = excluded.concurrency_model,
                latency = excluded.latency,
                n_cores = excluded.n_cores,
                rps = excluded.rps
            """,
            runs,
        )
        output.executemany(
            """
            INSERT INTO request_response_metrics (
                run_id, start_time, thread_startup_latency, response_time,
                delivered, successful, method
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            metrics,
        )
        output.commit()


def process_experiment_data(
    source_database: Path,
    output_database: Path,
    duration_seconds: int,
) -> None:
    run_id = clean_data(source_database, duration_seconds)
    transfer_data(source_database, output_database, run_id)
    print(
        f"[OK] Processed run {run_id}: deleted out-of-range metrics "
        f"and transferred data to {output_database}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clean and transfer post-experiment SQLite data."
    )
    parser.add_argument(
        "--source-database",
        type=Path,
        default=Path("db/scientificmeasurement.db"),
    )
    parser.add_argument(
        "--output-database",
        type=Path,
        default=Path("db/processed_experiment_data.db"),
    )
    parser.add_argument(
        "--duration-seconds",
        type=int,
        default=int(os.environ.get("DURATION_SECONDS", "50")),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    process_experiment_data(
        args.source_database,
        args.output_database,
        args.duration_seconds,
    )


if __name__ == "__main__":
    main()