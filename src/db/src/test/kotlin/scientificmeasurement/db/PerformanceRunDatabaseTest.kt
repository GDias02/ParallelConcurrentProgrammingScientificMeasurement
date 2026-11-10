package scientificmeasurement.db

import scientificmeasurement.db.entity.PerformanceMetrics
import scientificmeasurement.db.entity.PerformanceRun
import scientificmeasurement.db.entity.RequestTypeMetrics
import scientificmeasurement.db.repositories.PerformanceRunRepository
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class PerformanceRunDatabaseTest {
    @Test
    fun `creates and reads a performance run with metrics`() {
        PerformanceRunRepository("jdbc:sqlite:file:performance-run-round-trip?mode=memory&cache=shared").use {
            val run = performanceRun(1L)

            it.create(run)

            assertEquals(run, it.findById(1L))
        }
    }

    @Test
    fun `finds runs in ordered pages and deletes one run`() {
        PerformanceRunRepository("jdbc:sqlite:file:performance-run-pages?mode=memory&cache=shared").use {
            it.create(performanceRun(2L))
            it.create(performanceRun(1L))
            it.create(performanceRun(3L))

            assertEquals(listOf(1L, 2L), it.findAll(page = 1, pageSize = 2).map(PerformanceRun::id))
            assertEquals(listOf(3L), it.findAll(page = 2, pageSize = 2).map(PerformanceRun::id))

            it.delete(2L)

            assertNull(it.findById(2L))
            assertEquals(listOf(1L, 3L), it.findAll().map(PerformanceRun::id))
        }
    }

    @Test
    fun `deletes all performance runs`() {
        PerformanceRunRepository("jdbc:sqlite:file:performance-run-delete-all?mode=memory&cache=shared").use {
            it.create(performanceRun(1L))
            it.create(performanceRun(2L))

            it.deleteAll()

            assertEquals(emptyList(), it.findAll())
        }
    }

    private fun performanceRun(id: Long) =
        PerformanceRun(
            id = id,
            requestsPerSecond = 100.0 + id,
            cores = 4,
            latency = 12.5,
            metrics = PerformanceMetrics(
                id = id + 100,
                meanResponseTime = 10.0,
                medianResponseTime = 9.0,
                standardDeviationResponseTime = 2.0,
                p90ResponseTime = 14.0,
                p95ResponseTime = 18.0,
                requestsSent = 1000,
                responseTimeByRequestType = mapOf(
                    "GET" to RequestTypeMetrics(8.0, 7.0, 1.0),
                    "POST" to RequestTypeMetrics(12.0, 11.0, 3.0),
                ),
                successfulRequests = 970,
                unsuccessfulRequests = 30,
                retries = 10,
                lostRequests = 2,
                dataSentBytesPerSecond = 2048.0,
                dataReceivedBytesPerSecond = 4096.0,
            ),
        )
}
