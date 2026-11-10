package scientificmeasurement.mockserver

import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

class MockServer {
    private val records = ConcurrentHashMap<Long, JsonObject>()
    private val nextId = AtomicLong()

    fun handle(request: Request): Boolean = process(request)

    fun read(id: Long): JsonObject? = records[id]

    fun size(): Int = records.size

    private fun process(request: Request): Boolean =
        when (request.method) {
            Method.CREATE -> create(request.body)
            Method.READ -> readRecord(request.body)
            Method.UPDATE -> update(request.body)
            Method.DELETE -> delete(request.body)
        }

    private fun create(body: JsonObject): Boolean {
        val id = body.id ?: nextId.incrementAndGet()
        if (records.putIfAbsent(id, body.withId(id)) != null) {
            return false
        }
        return true
    }

    private fun readRecord(body: JsonObject): Boolean =
        body.id?.let(records::containsKey) ?: false

    private fun update(body: JsonObject): Boolean {
        val id = body.id ?: return false
        if (!records.containsKey(id)) {
            return false
        }
        records[id] = body
        return true
    }

    private fun delete(body: JsonObject): Boolean =
        body.id?.let { records.remove(it) != null } ?: false

}
