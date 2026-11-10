package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.Method
import scientificmeasurement.db.entity.Request
import java.sql.Connection
import java.sql.PreparedStatement

internal class JdbcRequestRepository(
    private val connection: Connection,
) {
    @Synchronized
    fun save(request: Request) {
        connection.autoCommit = false
        try {
            upsertRequest(request)
            deleteParams(request.id)
            insertParams(request)
            connection.commit()
        } catch (exception: Exception) {
            connection.rollback()
            throw exception
        } finally {
            connection.autoCommit = true
        }
    }

    @Synchronized
    fun findById(id: Long): Request? =
        queryRequests(
            sql = """
                SELECT r.id, r.method, p.param_key, p.param_value
                FROM requests r
                LEFT JOIN request_params p ON p.request_id = r.id
                WHERE r.id = ?
                """.trimIndent(),
            bind = { it.setLong(1, id) },
        ).firstOrNull()

    @Synchronized
    fun findAll(): List<Request> =
        queryRequests(
            """
            SELECT r.id, r.method, p.param_key, p.param_value
            FROM requests r
            LEFT JOIN request_params p ON p.request_id = r.id
            ORDER BY r.id, p.param_key
            """.trimIndent(),
        )

    @Synchronized
    fun findPage(page: Int, pageSize: Int): List<Request> {
        require(page > 0) { "Page must be greater than zero" }
        require(pageSize > 0) { "Page size must be greater than zero" }

        val offset = (page.toLong() - 1) * pageSize
        require(offset <= Int.MAX_VALUE) { "Page offset is too large" }

        return queryRequests(
            sql = """
                SELECT r.id, r.method, p.param_key, p.param_value
                FROM (
                    SELECT id, method
                    FROM requests
                    ORDER BY id
                    LIMIT ? OFFSET ?
                ) r
                LEFT JOIN request_params p ON p.request_id = r.id
                ORDER BY r.id, p.param_key
                """.trimIndent(),
            bind = {
                it.setInt(1, pageSize)
                it.setLong(2, offset)
            },
        )
    }

    @Synchronized
    fun findByMethod(method: Method): List<Request> =
        queryRequests(
            sql = """
                SELECT r.id, r.method, p.param_key, p.param_value
                FROM requests r
                LEFT JOIN request_params p ON p.request_id = r.id
                WHERE r.method = ?
                ORDER BY r.id, p.param_key
                """.trimIndent(),
            bind = { it.setString(1, method.name) },
        )

    private fun upsertRequest(request: Request) {
        connection.prepareStatement(
            """
            INSERT INTO requests (id, method)
            VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET method = excluded.method
            """.trimIndent(),
        ).use { statement ->
            statement.setLong(1, request.id)
            statement.setString(2, request.method.name)
            statement.executeUpdate()
        }
    }

    private fun deleteParams(requestId: Long) {
        connection.prepareStatement(
            "DELETE FROM request_params WHERE request_id = ?",
        ).use { statement ->
            statement.setLong(1, requestId)
            statement.executeUpdate()
        }
    }

    private fun insertParams(request: Request) {
        if (request.params.isEmpty()) {
            return
        }

        connection.prepareStatement(
            """
            INSERT INTO request_params (request_id, param_key, param_value)
            VALUES (?, ?, ?)
            """.trimIndent(),
        ).use { statement ->
            request.params.forEach { (key, value) ->
                statement.setLong(1, request.id)
                statement.setString(2, key)
                statement.setString(3, value)
                statement.addBatch()
            }
            statement.executeBatch()
        }
    }

    private fun queryRequests(
        sql: String,
        bind: (PreparedStatement) -> Unit = {},
    ): List<Request> {
        data class Row(
            val id: Long,
            val method: Method,
            val params: MutableMap<String, String> = linkedMapOf(),
        )

        val rows = linkedMapOf<Long, Row>()
        connection.prepareStatement(sql).use { statement ->
            bind(statement)
            statement.executeQuery().use { resultSet ->
                while (resultSet.next()) {
                    val id = resultSet.getLong("id")
                    val row = rows.getOrPut(id) {
                        Row(id, Method.valueOf(resultSet.getString("method")))
                    }
                    resultSet.getString("param_key")?.let { key ->
                        row.params[key] = resultSet.getString("param_value")
                    }
                }
            }
        }
        return rows.values.map { Request(it.id, it.method, it.params.toMap()) }
    }
}
