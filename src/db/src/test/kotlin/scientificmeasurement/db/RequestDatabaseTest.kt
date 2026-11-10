package scientificmeasurement.db

import scientificmeasurement.db.entity.Method
import scientificmeasurement.db.entity.Request
import scientificmeasurement.db.repositories.RequestRepository
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class RequestDatabaseTest {
    @Test
    fun `saves and reads request with params`() {
        RequestRepository("jdbc:sqlite:file:request-round-trip?mode=memory&cache=shared").use { database ->
            val request = Request(1L, Method.CREATE, mapOf("name" to "sample", "count" to "2"))

            database.save(request)

            assertEquals(request, database.findById(1L))
        }
    }

    @Test
    fun `saving an existing id replaces its method and params`() {
        RequestRepository("jdbc:sqlite:file:request-update?mode=memory&cache=shared").use { database ->
            database.save(Request(1L, Method.CREATE, mapOf("old" to "value")))
            database.save(Request(1L, Method.UPDATE, mapOf("new" to "value")))

            assertEquals(
                Request(1L, Method.UPDATE, mapOf("new" to "value")),
                database.findById(1L),
            )
        }
    }

    @Test
    fun `reads all requests and filters by method`() {
        RequestRepository("jdbc:sqlite:file:request-filter?mode=memory&cache=shared").use { database ->
            database.save(Request(2L, Method.READ))
            database.save(Request(1L, Method.CREATE))
            database.save(Request(3L, Method.READ))

            assertEquals(listOf(1L, 2L, 3L), database.findAll().map(Request::id))
            assertEquals(listOf(2L, 3L), database.findByMethod(Method.READ).map(Request::id))
            assertNull(database.findById(99L))
        }
    }

    @Test
    fun `reads requests in ordered pages`() {
        RequestRepository("jdbc:sqlite:file:request-pages?mode=memory&cache=shared").use { database ->
            (1L..5L).forEach { id ->
                database.save(Request(id, Method.READ))
            }

            assertEquals(listOf(1L, 2L), database.findPage(page = 1, pageSize = 2).map(Request::id))
            assertEquals(listOf(3L, 4L), database.findPage(page = 2, pageSize = 2).map(Request::id))
            assertEquals(listOf(5L), database.findPage(page = 3, pageSize = 2).map(Request::id))
            assertEquals(emptyList(), database.findPage(page = 4, pageSize = 2))
        }
    }

    @Test
    fun `rejects invalid page arguments`() {
        RequestRepository("jdbc:sqlite:file:request-invalid-pages?mode=memory&cache=shared").use { database ->
            kotlin.test.assertFailsWith<IllegalArgumentException> {
                database.findPage(page = 0, pageSize = 10)
            }
            kotlin.test.assertFailsWith<IllegalArgumentException> {
                database.findPage(page = 1, pageSize = 0)
            }
        }
    }
}
