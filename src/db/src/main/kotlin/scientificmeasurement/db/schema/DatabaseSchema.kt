package scientificmeasurement.db.schema

import java.sql.Connection

object DatabaseSchema {
    fun create(connection: Connection) {
        connection.createStatement().use { statement ->
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id BIGINT PRIMARY KEY,
                    start_time BIGINT NOT NULL,
                    end_time BIGINT NOT NULL,
                    name TEXT NOT NULL,
                    concurrency_primitive TEXT NOT NULL,
                    concurrency_model TEXT NOT NULL,
                    latency INTEGER NOT NULL,
                    n_cores INTEGER NOT NULL,
                    rps INTEGER NOT NULL
                )
                """.trimIndent(),
            )
            statement.executeUpdate(
                """
                CREATE TABLE IF NOT EXISTS request_response_metrics (
                    run_id BIGINT NOT NULL,
                    start_time BIGINT NOT NULL,
                    thread_startup_latency BIGINT NOT NULL,
                    response_time BIGINT NOT NULL,
                    delivered BOOLEAN NOT NULL,
                    successful BOOLEAN NOT NULL,
                    method TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
                )
                """.trimIndent(),
            )
            if (!requestResponseMetricsHasStartTime(connection)) {
                statement.executeUpdate(
                    """
                    ALTER TABLE request_response_metrics
                    ADD COLUMN start_time BIGINT NOT NULL DEFAULT 0
                    """.trimIndent(),
                )
            }
        }
    }

    private fun requestResponseMetricsHasStartTime(connection: Connection): Boolean {
        connection.createStatement().use { statement ->
            statement.executeQuery("PRAGMA table_info(request_response_metrics)").use { resultSet ->
                while (resultSet.next()) {
                    if (resultSet.getString("name") == "start_time") {
                        return true
                    }
                }
            }
        }
        return false
    }
}
