package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.PerformanceRun
import scientificmeasurement.db.schema.DatabaseConnection
import scientificmeasurement.db.schema.DatabaseSchema
import java.sql.Connection

class PerformanceRunRepository(
    jdbcUrl: String = DEFAULT_JDBC_URL,
) : AutoCloseable {
    private val connection: Connection = DatabaseConnection.open(jdbcUrl)
    private val repository = JdbcPerformanceRunRepository(connection)

    init {
        DatabaseSchema.create(connection)
    }

    fun create(performanceRun: PerformanceRun) {
        repository.create(performanceRun)
    }

    fun findById(id: Long): PerformanceRun? =
        repository.findById(id)

    fun findAll(): List<PerformanceRun> =
        repository.findAll()

    fun findAll(page: Int, pageSize: Int): List<PerformanceRun> =
        repository.findAll(page, pageSize)

    fun delete(id: Long) {
        repository.delete(id)
    }

    fun deleteAll() {
        repository.deleteAll()
    }

    override fun close() {
        connection.close()
    }

    private companion object {
        const val DEFAULT_JDBC_URL = DatabaseConnection.DEFAULT_JDBC_URL
    }
}
