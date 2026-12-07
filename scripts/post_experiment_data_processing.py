import argparse
import csv
import os
import re
import sqlite3
from pathlib import Path

NANOSECONDS_PER_SECOND = 1_000_000_000


def clean_data(source_database: Path, duration_seconds: int) -> int:
    print("Cleaning the data")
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
    print("Transfering the data")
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
        output.execute(
            "DELETE FROM request_response_metrics WHERE run_id = ?",
            (run_id,),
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


def find_process_power_metrics_file(power_metrics_file: Path) -> Path:
    """powerjoular -p <PID> -f name.csv also writes name-<PID>.csv with per-process data."""
    pattern = re.compile(rf"^{re.escape(power_metrics_file.stem)}-\d+\.csv$")
    candidates = [
        path
        for path in power_metrics_file.parent.glob(f"{power_metrics_file.stem}-*.csv")
        if pattern.match(path.name)
    ]
    if not candidates:
        raise RuntimeError(
            f"No per-process power metrics CSV found for {power_metrics_file}"
        )
    if len(candidates) > 1:
        print(
            f"[WARNING] Multiple per-process power CSVs for {power_metrics_file}; "
            f"using the newest: {[path.name for path in candidates]}"
        )
    return max(candidates, key=lambda path: path.stat().st_mtime)


def transfer_power_metrics(
    output_database: Path,
    run_id: int,
    power_metrics_file: Path,
    table_name: str = "power_metrics",
) -> int:
    print(f"Transfering power metrics from {power_metrics_file} into {table_name}")
    if not power_metrics_file.is_file():
        raise RuntimeError(f"No power metrics CSV found: {power_metrics_file}")

    power_metrics_csv = power_metrics_file

    with power_metrics_csv.open("r", newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise RuntimeError(f"Power metrics CSV has no header: {power_metrics_csv}")

        def normalize(column: str) -> str:
            return "".join(character.lower() for character in column if character.isalnum())

        columns = {normalize(column): column for column in reader.fieldnames}
        timestamp_column = next(
            (columns[name] for name in ("timestamp", "time") if name in columns),
            None,
        )
        cpu_usage_column = next(
            (
                columns[name]
                for name in ("cpuusage", "cpuutilization", "cpuutilisation")
                if name in columns
            ),
            None,
        )
        cpu_power_column = next(
            (columns[name] for name in ("cpupower", "power") if name in columns),
            None,
        )

        missing_columns = [
            name
            for name, column in (
                ("Timestamp", timestamp_column),
                ("CPU Usage", cpu_usage_column),
                ("CPU Power", cpu_power_column),
            )
            if column is None
        ]
        if missing_columns:
            raise RuntimeError(
                f"Power metrics CSV {power_metrics_csv} is missing columns: "
                f"{', '.join(missing_columns)}"
            )

        rows = list(reader)
        if rows:
            rows = rows[:-1]

        power_metrics = [
            (
                run_id,
                row[timestamp_column].strip(),
                float(row[cpu_usage_column]),
                float(row[cpu_power_column]),
            )
            for row in rows
        ]

    with sqlite3.connect(output_database) as output:
        output.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {table_name} (
                run_id BIGINT NOT NULL,
                timestamp TEXT NOT NULL,
                cpu_usage REAL NOT NULL,
                cpu_power REAL NOT NULL,
                FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
            )
            """,
        )
        output.execute(f"DELETE FROM {table_name} WHERE run_id = ?", (run_id,))
        output.executemany(
            f"""
            INSERT INTO {table_name} (run_id, timestamp, cpu_usage, cpu_power)
            VALUES (?, ?, ?, ?)
            """,
            power_metrics,
        )
        output.commit()

    return len(power_metrics)


def transfer_memory_consumption(
    output_database: Path,
    run_id: int,
    memory_metrics_file: Path,
) -> int:
    if not memory_metrics_file.is_file():
        raise RuntimeError(f"No memory consumption CSV found: {memory_metrics_file}")

    memory_consumption_csv = memory_metrics_file

    with memory_consumption_csv.open(
        "r", newline="", encoding="utf-8-sig"
    ) as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise RuntimeError(
                f"Memory consumption CSV has no header: "
                f"{memory_consumption_csv}"
            )

        def normalize(column: str) -> str:
            return "".join(
                character.lower()
                for character in column
                if character.isalnum()
            )

        columns = {normalize(column): column for column in reader.fieldnames}
        hour_column = next(
            (columns[name] for name in ("hora", "time", "timestamp") if name in columns),
            None,
        )
        rss_column = next(
            (
                columns[name]
                for name in ("rsskb", "rss")
                if name in columns
            ),
            None,
        )

        missing_columns = [
            name
            for name, column in (
                ("hora", hour_column),
                ("rss_kb", rss_column),
            )
            if column is None
        ]
        if missing_columns:
            raise RuntimeError(
                f"Memory consumption CSV {memory_consumption_csv} "
                f"is missing columns: {', '.join(missing_columns)}"
            )

        memory_consumption = [
            (
                run_id,
                row[hour_column].strip(),
                int(row[rss_column].strip()),
            )
            for row in reader
            if row[hour_column].strip() and row[rss_column].strip()
        ]

    with sqlite3.connect(output_database) as output:
        output.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_consumption (
                run_id BIGINT NOT NULL,
                hora TEXT NOT NULL,
                rss_kb INTEGER NOT NULL,
                FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
            )
            """,
        )
        output.execute(
            "DELETE FROM memory_consumption WHERE run_id = ?",
            (run_id,),
        )
        output.executemany(
            """
            INSERT INTO memory_consumption (run_id, hora, rss_kb)
            VALUES (?, ?, ?)
            """,
            memory_consumption,
        )
        output.commit()

    return len(memory_consumption)


def process_experiment_data(
    source_database: Path,
    output_database: Path,
    duration_seconds: int,
    power_metrics_file: Path,
    memory_metrics_file: Path,
) -> None:
    # Resolve every input file up front so a missing file fails before any DB write.
    process_power_metrics_file = find_process_power_metrics_file(power_metrics_file)
    for path in (power_metrics_file, memory_metrics_file):
        if not path.is_file():
            raise RuntimeError(f"Metrics CSV not found: {path}")

    run_id = clean_data(source_database, duration_seconds)
    transfer_data(source_database, output_database, run_id)
    # power_metrics keeps the system-wide data (same meaning as previously stored runs);
    # process_power_metrics holds the JVM process's own CPU usage / power estimation.
    # This data is not needed
    power_metrics_count = transfer_power_metrics(
        output_database,
        run_id,
        power_metrics_file,
        "power_metrics",
    )
    process_power_metrics_count = transfer_power_metrics(
        output_database,
        run_id,
        process_power_metrics_file,
        "process_power_metrics",
    )
    memory_metrics_count = transfer_memory_consumption(
        output_database,
        run_id,
        memory_metrics_file,
    )

    # Only delete the CSVs once everything has been committed.
    for path in (power_metrics_file, process_power_metrics_file, memory_metrics_file):
        path.unlink()
        print(f"[OK] Deleted {path}")

    print(
        f"[OK] Processed run {run_id}: deleted out-of-range metrics "
        f"and transferred data to {output_database}"
    )
    if power_metrics_count:
        print(
            f"[OK] Transferred {power_metrics_count} system power metrics "
            f"for run {run_id}"
        )
    if process_power_metrics_count:
        print(
            f"[OK] Transferred {process_power_metrics_count} process power metrics "
            f"for run {run_id}"
        )
    if memory_metrics_count:
        print(
            f"[OK] Transferred {memory_metrics_count} memory "
            f"consumption samples for run {run_id}"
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
    parser.add_argument(
        "--power-metrics-file",
        type=Path,
    )
    parser.add_argument(
        "--memory-metrics-file",
        type=Path,
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.power_metrics_file is None or args.memory_metrics_file is None:
        raise RuntimeError(
            "Both --power-metrics-file and --memory-metrics-file are required"
        )
    print("Power metric file and memory file metrics", args.power_metrics_file, args.memory_metrics_file,)

    process_experiment_data(
        args.source_database,
        args.output_database,
        args.duration_seconds,
        args.power_metrics_file,
        args.memory_metrics_file,
    )


if __name__ == "__main__":
    main()
