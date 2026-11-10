package scientificmeasurement.db.repositories

import scientificmeasurement.db.entity.PerformanceMetrics
import scientificmeasurement.db.entity.PerformanceRun
import scientificmeasurement.db.entity.RequestTypeMetrics
import java.sql.Connection
import java.sql.PreparedStatement

internal class JdbcPerformanceRunRepository(
    private val connection: Connection,
) {
    @Synchronized
    fun create(performanceRun: PerformanceRun) {
        connection.autoCommit = false
        try {
            connection.prepareStatement(
                """
                INSERT INTO performance_metrics (
                    id, mean_response_time, median_response_time,
                    standard_deviation_response_time, p90_response_time,
                    p95_response_time, requests_sent, successful_requests,
                    unsuccessful_requests, retries, lost_requests,
                    data_sent_bytes_per_second, data_received_bytes_per_second
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """.trimIndent(),
            ).use { statement ->
                bindMetrics(statement, performanceRun.metrics)
                statement.executeUpdate()
            }
            insertRequestTypeMetrics(performanceRun.metrics)
            connection.prepareStatement(
                """
                INSERT INTO performance_runs
                    (id, requests_per_second, cores, latency, metrics_id)
                VALUES (?, ?, ?, ?, ?)
                """.trimIndent(),
            ).use { statement ->
                statement.setLong(1, performanceRun.id)
                statement.setDouble(2, performanceRun.requestsPerSecond)
                statement.setInt(3, performanceRun.cores)
                statement.setDouble(4, performanceRun.latency)
                statement.setLong(5, performanceRun.metrics.id)
                statement.executeUpdate()
            }
            connection.commit()
        } catch (exception: Exception) {
            connection.rollback()
            throw exception
        } finally {
            connection.autoCommit = true
        }
    }

    @Synchronized
    fun findById(id: Long): PerformanceRun? =
        queryRuns(
            """
            SELECT r.id, r.requests_per_second, r.cores, r.latency,
                   m.id AS metrics_id, m.mean_response_time,
                   m.median_response_time, m.standard_deviation_response_time,
                   m.p90_response_time, m.p95_response_time, m.requests_sent,
                   m.successful_requests, m.unsuccessful_requests, m.retries,
                   m.lost_requests, m.data_sent_bytes_per_second,
                   m.data_received_bytes_per_second,
                   t.request_type, t.mean_response_time AS type_mean_response_time,
                   t.median_response_time AS type_median_response_time,
                   t.standard_deviation_response_time AS type_standard_deviation_response_time
            FROM performance_runs r
            JOIN performance_metrics m ON m.id = r.metrics_id
            LEFT JOIN request_type_metrics t ON t.metrics_id = m.id
            WHERE r.id = ?
            ORDER BY r.id, t.request_type
            """.trimIndent(),
        ) { it.setLong(1, id) }.firstOrNull()

    @Synchronized
    fun findAll(): List<PerformanceRun> =
        queryRuns(
            """
            SELECT r.id, r.requests_per_second, r.cores, r.latency,
                   m.id AS metrics_id, m.mean_response_time,
                   m.median_response_time, m.standard_deviation_response_time,
                   m.p90_response_time, m.p95_response_time, m.requests_sent,
                   m.successful_requests, m.unsuccessful_requests, m.retries,
                   m.lost_requests, m.data_sent_bytes_per_second,
                   m.data_received_bytes_per_second,
                   t.request_type, t.mean_response_time AS type_mean_response_time,
                   t.median_response_time AS type_median_response_time,
                   t.standard_deviation_response_time AS type_standard_deviation_response_time
            FROM performance_runs r
            JOIN performance_metrics m ON m.id = r.metrics_id
            LEFT JOIN request_type_metrics t ON t.metrics_id = m.id
            ORDER BY r.id, t.request_type
            """.trimIndent(),
        )

    @Synchronized
    fun findAll(page: Int, pageSize: Int): List<PerformanceRun> {
        require(page > 0) { "Page must be greater than zero" }
        require(pageSize > 0) { "Page size must be greater than zero" }
        val offset = (page.toLong() - 1) * pageSize
        require(offset <= Int.MAX_VALUE) { "Page offset is too large" }

        return queryRuns(
            """
            SELECT r.id, r.requests_per_second, r.cores, r.latency,
                   m.id AS metrics_id, m.mean_response_time,
                   m.median_response_time, m.standard_deviation_response_time,
                   m.p90_response_time, m.p95_response_time, m.requests_sent,
                   m.successful_requests, m.unsuccessful_requests, m.retries,
                   m.lost_requests, m.data_sent_bytes_per_second,
                   m.data_received_bytes_per_second,
                   t.request_type, t.mean_response_time AS type_mean_response_time,
                   t.median_response_time AS type_median_response_time,
                   t.standard_deviation_response_time AS type_standard_deviation_response_time
            FROM (
                SELECT id, requests_per_second, cores, latency, metrics_id
                FROM performance_runs
                ORDER BY id
                LIMIT ? OFFSET ?
            ) r
            JOIN performance_metrics m ON m.id = r.metrics_id
            LEFT JOIN request_type_metrics t ON t.metrics_id = m.id
            ORDER BY r.id, t.request_type
            """.trimIndent(),
        ) {
            it.setInt(1, pageSize)
            it.setLong(2, offset)
        }
    }

    @Synchronized
    fun delete(id: Long) {
        connection.autoCommit = false
        try {
            val metricsId = connection.prepareStatement(
                "SELECT metrics_id FROM performance_runs WHERE id = ?",
            ).use { statement ->
                statement.setLong(1, id)
                statement.executeQuery().use { resultSet ->
                    if (resultSet.next()) resultSet.getLong(1) else null
                }
            }
            if (metricsId != null) {
                deleteByMetricsId(metricsId)
            }
            connection.commit()
        } catch (exception: Exception) {
            connection.rollback()
            throw exception
        } finally {
            connection.autoCommit = true
        }
    }

    @Synchronized
    fun deleteAll() {
        connection.autoCommit = false
        try {
            connection.createStatement().use { statement ->
                statement.executeUpdate("DELETE FROM request_type_metrics")
                statement.executeUpdate("DELETE FROM performance_runs")
                statement.executeUpdate("DELETE FROM performance_metrics")
            }
            connection.commit()
        } catch (exception: Exception) {
            connection.rollback()
            throw exception
        } finally {
            connection.autoCommit = true
        }
    }

    private fun insertRequestTypeMetrics(metrics: PerformanceMetrics) {
        connection.prepareStatement(
            """
            INSERT INTO request_type_metrics
                (metrics_id, request_type, mean_response_time,
                 median_response_time, standard_deviation_response_time)
            VALUES (?, ?, ?, ?, ?)
            """.trimIndent(),
        ).use { statement ->
            metrics.responseTimeByRequestType.forEach { (requestType, typeMetrics) ->
                statement.setLong(1, metrics.id)
                statement.setString(2, requestType)
                statement.setDouble(3, typeMetrics.meanResponseTime)
                statement.setDouble(4, typeMetrics.medianResponseTime)
                statement.setDouble(5, typeMetrics.standardDeviationResponseTime)
                statement.addBatch()
            }
            statement.executeBatch()
        }
    }

    private fun deleteByMetricsId(metricsId: Long) {
        connection.prepareStatement("DELETE FROM request_type_metrics WHERE metrics_id = ?").use {
            it.setLong(1, metricsId)
            it.executeUpdate()
        }
        connection.prepareStatement("DELETE FROM performance_runs WHERE metrics_id = ?").use {
            it.setLong(1, metricsId)
            it.executeUpdate()
        }
        connection.prepareStatement("DELETE FROM performance_metrics WHERE id = ?").use {
            it.setLong(1, metricsId)
            it.executeUpdate()
        }
    }

    private fun bindMetrics(statement: PreparedStatement, metrics: PerformanceMetrics) {
        statement.setLong(1, metrics.id)
        statement.setDouble(2, metrics.meanResponseTime)
        statement.setDouble(3, metrics.medianResponseTime)
        statement.setDouble(4, metrics.standardDeviationResponseTime)
        statement.setDouble(5, metrics.p90ResponseTime)
        statement.setDouble(6, metrics.p95ResponseTime)
        statement.setLong(7, metrics.requestsSent)
        statement.setLong(8, metrics.successfulRequests)
        statement.setLong(9, metrics.unsuccessfulRequests)
        statement.setLong(10, metrics.retries)
        statement.setLong(11, metrics.lostRequests)
        statement.setDouble(12, metrics.dataSentBytesPerSecond)
        statement.setDouble(13, metrics.dataReceivedBytesPerSecond)
    }

    private fun queryRuns(
        sql: String,
        bind: (PreparedStatement) -> Unit = {},
    ): List<PerformanceRun> {
        data class Row(
            val run: PerformanceRun,
            val typeMetrics: MutableMap<String, RequestTypeMetrics> = linkedMapOf(),
        )

        val rows = linkedMapOf<Long, Row>()
        connection.prepareStatement(sql).use { statement ->
            bind(statement)
            statement.executeQuery().use { resultSet ->
                while (resultSet.next()) {
                    val runId = resultSet.getLong("id")
                    val row = rows.getOrPut(runId) {
                        val metrics = PerformanceMetrics(
                            id = resultSet.getLong("metrics_id"),
                            meanResponseTime = resultSet.getDouble("mean_response_time"),
                            medianResponseTime = resultSet.getDouble("median_response_time"),
                            standardDeviationResponseTime = resultSet.getDouble("standard_deviation_response_time"),
                            p90ResponseTime = resultSet.getDouble("p90_response_time"),
                            p95ResponseTime = resultSet.getDouble("p95_response_time"),
                            requestsSent = resultSet.getLong("requests_sent"),
                            successfulRequests = resultSet.getLong("successful_requests"),
                            unsuccessfulRequests = resultSet.getLong("unsuccessful_requests"),
                            retries = resultSet.getLong("retries"),
                            lostRequests = resultSet.getLong("lost_requests"),
                            dataSentBytesPerSecond = resultSet.getDouble("data_sent_bytes_per_second"),
                            dataReceivedBytesPerSecond = resultSet.getDouble("data_received_bytes_per_second"),
                        )
                        Row(
                            PerformanceRun(
                                id = runId,
                                requestsPerSecond = resultSet.getDouble("requests_per_second"),
                                cores = resultSet.getInt("cores"),
                                latency = resultSet.getDouble("latency"),
                                metrics = metrics,
                            ),
                        )
                    }
                    resultSet.getString("request_type")?.let { requestType ->
                        row.typeMetrics[requestType] = RequestTypeMetrics(
                            meanResponseTime = resultSet.getDouble("type_mean_response_time"),
                            medianResponseTime = resultSet.getDouble("type_median_response_time"),
                            standardDeviationResponseTime =
                                resultSet.getDouble("type_standard_deviation_response_time"),
                        )
                    }
                }
            }
        }
        return rows.values.map { it.run.copy(metrics = it.run.metrics.copy(responseTimeByRequestType = it.typeMetrics)) }
    }
}
