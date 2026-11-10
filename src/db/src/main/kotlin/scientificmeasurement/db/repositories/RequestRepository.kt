package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.Method
import scientificmeasurement.db.entity.Request
import scientificmeasurement.db.schema.DatabaseConnection
import scientificmeasurement.db.schema.DatabaseSchema
import java.sql.Connection

class RequestRepository(
    jdbcUrl: String = DEFAULT_JDBC_URL,
) : AutoCloseable {
    private val connection: Connection = DatabaseConnection.open(jdbcUrl)
    private val repository = JdbcRequestRepository(connection)

    init {
        DatabaseSchema.create(connection)
    }

    fun save(request: Request) {
        repository.save(request)
    }

    fun findById(id: Long): Request? =
        repository.findById(id)

    fun findAll(): List<Request> =
        repository.findAll()

    fun findPage(page: Int, pageSize: Int): List<Request> =
        repository.findPage(page, pageSize)

    fun findByMethod(method: Method): List<Request> =
        repository.findByMethod(method)

    override fun close() {
        connection.close()
    }

    private companion object {
        const val DEFAULT_JDBC_URL = DatabaseConnection.DEFAULT_JDBC_URL
    }
}
