import sys
import sqlite3
import random
import hashlib
import json

from dataclasses import dataclass
from enum import Enum
from typing import Iterator


# -------------------------
# Configuration
# -------------------------

DB_PATH = "./db/scientificmeasurement.db"
REQUEST_COUNT = 3_000_000
BATCH_SIZE = 175_000
RANDOM_SEED = 57163

EXPECTED_PYTHON_VERSION = (3,14,4)


# -------------------------
# Models
# -------------------------

class RequestMethod(str, Enum):
    CREATE = "CREATE"
    READ = "READ"
    UPDATE = "UPDATE"
    DELETE = "DELETE"


@dataclass(frozen=True)
class RequestParam:
    key: str
    value: str


@dataclass(frozen=True)
class Request:
    id: int
    method: RequestMethod
    params: tuple[RequestParam, ...] = ()


# -------------------------
# Data Generator
# -------------------------

class RequestGenerator:

    PARAM_KEYS = (
        "user_id",
        "username",
        "email",
        "name",
        "status",
        "age",
        "role",
        "description",
        "category",
        "created_at",
        "updated_at",
        "resource_id",
        "limit",
        "offset",
        "sort",
    )

    def __init__(self, seed: int):
        self.rng = random.Random(seed)

    def generate_method(self) -> RequestMethod:
        roll = self.rng.randint(1,100)
        if roll < 65:
            return RequestMethod.READ
        elif roll < 90:
            return RequestMethod.CREATE
        elif roll < 95:
            return RequestMethod.UPDATE
        else:
            return RequestMethod.DELETE

    def generate_param_count(self) -> int:
        roll = self.rng.randint(1, 100)

        if roll <= 50:
            return 0
        elif roll <= 80:
            return 1
        elif roll <= 99:
            return 2
        else:
            return self.rng.randint(3, 5)

    def generate_param_value(self, key: str) -> str:

        values = {
            "status": ["ACTIVE", "INACTIVE", "PENDING", "DELETED"],
            "role": ["ADMIN", "USER", "MODERATOR"],
            "sort": ["ASC", "DESC"],
            "name": ["John", "Alice", "Michael", "Sarah", "David"],
            "category": ["TECH", "FINANCE", "SPORTS", "HEALTH"],
        }

        if key in values:
            return self.rng.choice(values[key])

        if key in ("user_id", "resource_id"):
            return str(self.rng.randint(1, 10000))

        if key == "age":
            return str(self.rng.randint(18, 90))

        if key == "limit":
            return str(self.rng.randint(10, 100))

        if key == "offset":
            return str(self.rng.randint(0, 1000))

        if key == "email":
            return f"user{self.rng.randint(1, 10000)}@example.com"

        if key == "username":
            return f"user_{self.rng.randint(1, 10000)}"

        if key in ("created_at", "updated_at"):
            month = self.rng.randint(1, 12)
            day = self.rng.randint(1, 28)
            return f"2026-{month:02d}-{day:02d}"

        return f"value_{self.rng.randint(1, 10000)}"

    def generate_params(self) -> tuple[RequestParam, ...]:

        count = self.generate_param_count()

        selected_keys = self.rng.sample(
            self.PARAM_KEYS,
            count
        )

        return tuple(
            RequestParam(
                key=key,
                value=self.generate_param_value(key)
            )
            for key in selected_keys
        )

    def generate(self, count: int) -> Iterator[Request]:

        for request_id in range(1, count + 1):
            yield Request(
                id=request_id,
                method=self.generate_method(),
                params=self.generate_params()
            )




# -------------------------
# Database
# -------------------------

class RequestRepository:

    def __init__(self, db_path: str):
        self.db_path = db_path

    def insert_many(
        self,
        requests: Iterator[Request],
        batch_size: int
    ) -> str:

        connection = sqlite3.connect(self.db_path)

        connection.execute("PRAGMA foreign_keys = ON")

        checksum = hashlib.sha256()

        total_requests = 0
        total_params = 0

        try:
            with connection:

                request_batch: list[tuple[int, str]] = []
                param_batch: list[tuple[int, str, str]] = []

                for request in requests:

                    request_batch.append((
                        request.id,
                        request.method.value
                    ))

                    for param in request.params:
                        param_batch.append((
                            request.id,
                            param.key,
                            param.value
                        ))

                    # Update checksum in generation order.
                    serialized = json.dumps(
                        {
                            "id": request.id,
                            "method": request.method.value,
                            "params": [
                                {"key": p.key, "value": p.value}
                                for p in request.params
                            ]
                        },
                        sort_keys=True,
                        separators=(",", ":")
                    )

                    checksum.update(serialized.encode("utf-8"))
                    checksum.update(b"\n")

                    if len(request_batch) >= batch_size:

                        self._flush_batch(
                            connection,
                            request_batch,
                            param_batch
                        )

                        total_requests += len(request_batch)
                        total_params += len(param_batch)

                        request_batch.clear()
                        param_batch.clear()

                        print(
                            f"Inserted {total_requests:,} / "
                            f"{REQUEST_COUNT:,} requests "
                            f"({total_requests / REQUEST_COUNT:.1%})"
                        )

                # Insert remaining records.
                if request_batch:

                    self._flush_batch(
                        connection,
                        request_batch,
                        param_batch
                    )

                    total_requests += len(request_batch)
                    total_params += len(param_batch)

            print("\nInsertion completed!")
            print(f"Requests: {total_requests:,}")
            print(f"Parameters: {total_params:,}")

            return checksum.hexdigest()

        finally:
            connection.close()

    @staticmethod
    def _flush_batch(
        connection: sqlite3.Connection,
        requests: list[tuple[int, str]],
        params: list[tuple[int, str, str]]
    ) -> None:

        connection.executemany(
            """
            INSERT INTO requests (id, method)
            VALUES (?, ?)
            """,
            requests
        )

        connection.executemany(
            """
            INSERT INTO request_params
            (request_id, param_key, param_value)
            VALUES (?, ?, ?)
            """,
            params
        )

# -------------------------
# Main
# -------------------------

def main() -> None:

    # Validate Environment
    if sys.version_info[:3] != EXPECTED_PYTHON_VERSION:
        raise RuntimeError(
            f"Expected Python {EXPECTED_PYTHON_VERSION}, "
            f"got {sys.version_info[:3]}"
            f"It's important to have the same python version in order to guarantee reproducible results"
        )


    generator = RequestGenerator(seed=RANDOM_SEED)

    repository = RequestRepository(DB_PATH)


    checksum = repository.insert_many(
        generator.generate(REQUEST_COUNT),
        BATCH_SIZE
    )

    print(f"\nDataset SHA-256: {checksum}")


if __name__ == "__main__":
    main()