package scientificmeasurement.requestgenerator

enum class RequestMethod {
    CREATE,
    READ,
    UPDATE,
    DELETE,
}

data class RequestParam(
    val key: String,
    val value: String,
)

data class Request(
    val id: Long,
    val method: RequestMethod,
    val params: List<RequestParam> = emptyList(),
)
