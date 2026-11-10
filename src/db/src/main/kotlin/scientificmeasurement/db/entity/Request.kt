package scientificmeasurement.db.entity

enum class Method {
    CREATE,
    READ,
    UPDATE,
    DELETE,
}

data class Request(
    val id: Long,
    val method: Method,
    val params: Map<String, String> = emptyMap(),
)
