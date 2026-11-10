package scientificmeasurement.mockserver

enum class Method {
    CREATE,
    READ,
    UPDATE,
    DELETE,
}

data class Request(
    val id: Long,
    val method: Method,
    val body: JsonObject,
)

typealias JsonObject = Map<String, Any?>
