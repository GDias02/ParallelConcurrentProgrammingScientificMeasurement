package scientificmeasurement.mockserver.suspending

import scientificmeasurement.mockserver.JsonObject
import scientificmeasurement.mockserver.Method
import scientificmeasurement.mockserver.Request

class MockSuspendingHttpClient(
    private val network: MockSuspendingNetwork,
) {
    suspend fun create(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.CREATE, body = jsonObject))

    suspend fun read(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.READ, body = jsonObject))

    suspend fun update(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.UPDATE, body = jsonObject))

    suspend fun delete(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.DELETE, body = jsonObject))

    private suspend fun send(request: Request): Boolean? = network.send(request)
}
