package scientificmeasurement.db.entity

data class RequestTypeMetrics(
    val meanResponseTime: Double,
    val medianResponseTime: Double,
    val standardDeviationResponseTime: Double,
)

data class PerformanceMetrics(
    val id: Long,
    val meanResponseTime: Double,
    val medianResponseTime: Double,
    val standardDeviationResponseTime: Double,
    val p90ResponseTime: Double,
    val p95ResponseTime: Double,
    val requestsSent: Long,
    val responseTimeByRequestType: Map<String, RequestTypeMetrics> = emptyMap(),
    val successfulRequests: Long,
    val unsuccessfulRequests: Long,
    val retries: Long,
    val lostRequests: Long,
    val dataSentBytesPerSecond: Double,
    val dataReceivedBytesPerSecond: Double,
)
