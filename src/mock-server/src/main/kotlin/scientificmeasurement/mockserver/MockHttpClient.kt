package scientificmeasurement.mockserver

class MockHttpClient(
    private val network: MockNetwork,
) {
    fun create(jsonObject: JsonObject): Boolean? =
        send(Request(method = Method.CREATE, body = jsonObject))

    fun read(jsonObject: JsonObject): Boolean? =
        send(Request(method = Method.READ, body = jsonObject))

    fun update(jsonObject: JsonObject): Boolean? =
        send(Request(method = Method.UPDATE, body = jsonObject))

    fun delete(jsonObject: JsonObject): Boolean? =
        send(Request(method = Method.DELETE, body = jsonObject))

    private fun send(request: Request): Boolean? = network.send(request)
}
