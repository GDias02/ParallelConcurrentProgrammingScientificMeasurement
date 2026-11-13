package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.db.schema.DatabaseConnection
import scientificmeasurement.db.schema.DatabaseSchema
import java.sql.Connection

class RequestResponseMetricRepository(
    jdbcUrl: String = DEFAULT_JDBC_URL,
) : AutoCloseable {
    private val connection: Connection = DatabaseConnection.open(jdbcUrl)

    init {
        DatabaseSchema.create(connection)
    }

    @Synchronized
    fun save(metric: RequestResponseMetric) {
        connection.prepareStatement(INSERT_SQL).use { statement ->
            bind(statement, metric)
            statement.executeUpdate()
        }
    }

    override fun close() {
        connection.close()
    }


    fun openBatch(chunkSize: Int): Batch {
        require(chunkSize > 0) { "Chunk size must be greater than zero" }
        return Batch(chunkSize)
    }

    /**
     * Must be accessed sequentially, not thread safe!
     */
    inner class Batch(
        private val chunkSize: Int,
    ) : AutoCloseable {
        private val statement = connection.prepareStatement(INSERT_SQL)
        private var pending = 0
        private var closed = false

        init {
            connection.autoCommit = false
        }

        fun save(metric: RequestResponseMetric) {
            check(!closed) { "Batch is closed" }
            bind(statement, metric)
            statement.addBatch()
            pending++
            if (pending == chunkSize) {
                commit()
            }
        }

        fun commit() {
            check(!closed) { "Batch is closed" }
            if (pending == 0) {
                return
            }
            statement.executeBatch()
            connection.commit()
            statement.clearBatch()
            pending = 0
        }

        override fun close() {
            if (!closed) {
                try {
                    commit()
                } catch (exception: Exception) {
                    connection.rollback()
                    throw exception
                } finally {
                    statement.close()
                    connection.autoCommit = true
                    closed = true
                }
            }
        }
    }

    private fun bind(
        statement: java.sql.PreparedStatement,
        metric: RequestResponseMetric,
    ) {
        statement.setLong(1, metric.runId)
        statement.setLong(2, metric.startTime)
        statement.setLong(3, metric.threadStartupLatency)
        statement.setLong(4, metric.responseTime)
        statement.setBoolean(5, metric.delivered)
        statement.setBoolean(6, metric.successful)
        statement.setString(7, metric.method.name)
    }

    private companion object {
        const val DEFAULT_JDBC_URL = DatabaseConnection.DEFAULT_JDBC_URL
        const val INSERT_SQL = """
            INSERT INTO request_response_metrics (
                run_id, start_time, thread_startup_latency, response_time,
                delivered, successful, method
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """
    }
}
