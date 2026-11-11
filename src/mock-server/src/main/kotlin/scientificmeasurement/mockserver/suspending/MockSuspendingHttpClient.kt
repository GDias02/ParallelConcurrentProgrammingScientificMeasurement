package scientificmeasurement.mockserver.suspending

import scientificmeasurement.requestgenerator.Request
import scientificmeasurement.requestgenerator.RequestMethod
import scientificmeasurement.requestgenerator.RequestParam


class MockSuspendingHttpClient(
    private val network: MockSuspendingNetwork,
) {
    suspend fun create(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.CREATE, params = params))

    suspend fun read(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.READ, params = params))

    suspend fun update(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.UPDATE, params = params))

    suspend fun delete(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.DELETE, params = params))

    suspend fun send(request: Request): Boolean? = network.send(request)
}
