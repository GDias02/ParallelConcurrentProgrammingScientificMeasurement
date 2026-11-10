package scientificmeasurement.db.entity

data class PerformanceRun(
    val id: Long,
    val requestsPerSecond: Double,
    val cores: Int,
    val latency: Double,
    val metrics: PerformanceMetrics,
)
