package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.schema.DatabaseConnection
import scientificmeasurement.db.schema.DatabaseSchema
import java.sql.Connection

class RunRepository(
    jdbcUrl: String = DEFAULT_JDBC_URL,
) : AutoCloseable {
    private val connection: Connection = DatabaseConnection.open(jdbcUrl)

    init {
        DatabaseSchema.create(connection)
    }

    @Synchronized
    fun save(run: Run) {
        connection.prepareStatement(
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
            """.trimIndent(),
        ).use { statement ->
            statement.setLong(1, run.id)
            statement.setLong(2, run.startTime)
            statement.setLong(3, run.endTime)
            statement.setString(4, run.name)
            statement.setString(5, run.concurrencyPrimitive)
            statement.setString(6, run.concurrencyModel)
            statement.setInt(7, run.latency)
            statement.setInt(8, run.nCores)
            statement.setInt(9, run.rps)
            statement.executeUpdate()
        }
    }

    @Synchronized
    fun updateTimes(id: Long, startTime: Long, endTime: Long) {
        connection.prepareStatement(
            """
            UPDATE runs
            SET start_time = ?, end_time = ?
            WHERE id = ?
            """.trimIndent(),
        ).use { statement ->
            statement.setLong(1, startTime)
            statement.setLong(2, endTime)
            statement.setLong(3, id)
            check(statement.executeUpdate() == 1) {
                "Run with id $id was not found"
            }
        }
    }

    override fun close() {
        connection.close()
    }

    private companion object {
        const val DEFAULT_JDBC_URL = DatabaseConnection.DEFAULT_JDBC_URL
    }
}
