package scientificmeasurement.mockserver.standard

import scientificmeasurement.mockserver.JsonObject
import scientificmeasurement.mockserver.Method
import scientificmeasurement.mockserver.Request

class MockHttpClient(
    private val network: MockNetwork,
) {
    fun create(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.CREATE, body = jsonObject))

    fun read(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.READ, body = jsonObject))

    fun update(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.UPDATE, body = jsonObject))

    fun delete(id: Long, jsonObject: JsonObject): Boolean? =
        send(Request(id = id, method = Method.DELETE, body = jsonObject))

    private fun send(request: Request): Boolean? = network.send(request)
}
