package scientificmeasurement.db.entity

import scientificmeasurement.requestgenerator.RequestMethod

data class RequestResponseMetric(
    val runId: Long,    // corresponding run
    val startTime: Long, // launch time in nanoseconds
    val threadStartupLatency: Long, // in nanoseconds
    val responseTime: Long, // in nanoseconds
    val delivered: Boolean,
    val successful: Boolean, 
    val method: RequestMethod,
)

data class Run(
    val id: Long, // must be the hashCode of self
    val startTime: Long, // in nanoseconds
    val endTime: Long, // in nanoseconds
    val name: String,
    val concurrencyPrimitive: String,
    val concurrencyModel: String,
    val latency: Int,
    val nCores: Int,
    val rps: Int // requests per second
)

fun idFromRun(
    randomFactor: Double,
    name: String,
    latency: Int,
    nCores: Int,
    rps: Int // requests per second
): Long = (
    randomFactor.hashCode() +
    name.hashCode() + 
    latency.hashCode() + 
    nCores.hashCode() +
    rps.hashCode()
    ).hashCode().toLong()
