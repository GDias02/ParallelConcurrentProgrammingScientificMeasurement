package scientificmeasurement.mockserver

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class MockServerTest {
    private val server = MockServer()
    private val network = MockNetwork(server::handle, random = { 0.0 })
    private val client = MockHttpClient(network)

    @Test
    fun `network delivers requests to the server`() {
        assertTrue(client.create(mapOf("id" to 1L, "name" to "sample"))!!)
        assertEquals(mapOf("id" to 1L, "name" to "sample"), server.read(1L))
    }

    @Test
    fun `server handles the complete CRUD lifecycle`() {
        assertTrue(client.create(mapOf("id" to 7L, "value" to 10))!!)
        assertTrue(client.update(mapOf("id" to 7L, "value" to 20))!!)
        assertEquals(20L, server.read(7L)?.get("value"))
        assertTrue(client.read(mapOf("id" to 7L))!!)
        assertTrue(client.delete(mapOf("id" to 7L))!!)
        assertNull(server.read(7L))
    }

    @Test
    fun `server rejects invalid requests`() {
        assertFalse(client.read(mapOf("id" to 1L))!!)
        assertFalse(client.update(mapOf("id" to 1L))!!)
        assertFalse(client.delete(mapOf("id" to 1L))!!)
    }

    @Test
    fun `network returns null when delivery fails`() {
        val network = MockNetwork(server::handle, random = { 1.0 })

        assertNull(network.send(Request(Method.READ, mapOf("id" to 1L))))
    }
}
