package scientificmeasurement.mockserver

enum class Method {
    CREATE,
    READ,
    UPDATE,
    DELETE,
}

data class Request(
    val method: Method,
    val body: JsonObject,
)

typealias JsonObject = Map<String, Any?>

val JsonObject.id: Long?
    get() = (this["id"] as? Number)?.toLong()

internal fun JsonObject.withId(id: Long): JsonObject =
    if (this["id"] == id) this else this + ("id" to id)
