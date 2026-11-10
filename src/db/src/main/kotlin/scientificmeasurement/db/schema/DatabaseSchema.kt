package scientificmeasurement.db.schema

import java.sql.Connection

object DatabaseSchema {
    fun create(connection: Connection) {
        connection.createStatement().use { statement ->
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS requests (
                    id BIGINT PRIMARY KEY,
                    method TEXT NOT NULL
                )
                """.trimIndent(),
            )
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS request_params (
                    request_id BIGINT NOT NULL,
                    param_key TEXT NOT NULL,
                    param_value TEXT NOT NULL,
                    PRIMARY KEY (request_id, param_key),
                    FOREIGN KEY (request_id) REFERENCES requests(id) ON DELETE CASCADE
                )
                """.trimIndent(),
            )
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS performance_metrics (
                    id BIGINT PRIMARY KEY,
                    mean_response_time DOUBLE NOT NULL,
                    median_response_time DOUBLE NOT NULL,
                    standard_deviation_response_time DOUBLE NOT NULL,
                    p90_response_time DOUBLE NOT NULL,
                    p95_response_time DOUBLE NOT NULL,
                    requests_sent BIGINT NOT NULL,
                    successful_requests BIGINT NOT NULL,
                    unsuccessful_requests BIGINT NOT NULL,
                    retries BIGINT NOT NULL,
                    lost_requests BIGINT NOT NULL,
                    data_sent_bytes_per_second DOUBLE NOT NULL,
                    data_received_bytes_per_second DOUBLE NOT NULL
                )
                """.trimIndent(),
            )
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS request_type_metrics (
                    metrics_id BIGINT NOT NULL,
                    request_type TEXT NOT NULL,
                    mean_response_time DOUBLE NOT NULL,
                    median_response_time DOUBLE NOT NULL,
                    standard_deviation_response_time DOUBLE NOT NULL,
                    PRIMARY KEY (metrics_id, request_type),
                    FOREIGN KEY (metrics_id) REFERENCES performance_metrics(id) ON DELETE CASCADE
                )
                """.trimIndent(),
            )
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS performance_runs (
                    id BIGINT PRIMARY KEY,
                    requests_per_second DOUBLE NOT NULL,
                    cores INTEGER NOT NULL,
                    latency DOUBLE NOT NULL,
                    metrics_id BIGINT NOT NULL UNIQUE,
                    FOREIGN KEY (metrics_id) REFERENCES performance_metrics(id) ON DELETE CASCADE
                )
                """.trimIndent(),
            )
        }
    }
}
