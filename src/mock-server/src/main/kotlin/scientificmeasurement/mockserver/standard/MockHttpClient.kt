package scientificmeasurement.mockserver.standard

import scientificmeasurement.requestgenerator.Request
import scientificmeasurement.requestgenerator.RequestMethod
import scientificmeasurement.requestgenerator.RequestParam

class MockHttpClient(
    private val network: MockNetwork,
) {
    fun create(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.CREATE, params = params))

    fun read(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.READ, params = params))

    fun update(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.UPDATE, params = params))

    fun delete(id: Long, params: List<RequestParam> = emptyList()): Boolean? =
        send(Request(id = id, method = RequestMethod.DELETE, params = params))

    fun send(request: Request): Boolean? = network.send(request)
}
