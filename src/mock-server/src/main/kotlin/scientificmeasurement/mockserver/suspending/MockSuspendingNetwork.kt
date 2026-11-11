package scientificmeasurement.mockserver.suspending

import kotlin.random.Random
import kotlinx.coroutines.delay
import scientificmeasurement.requestgenerator.Request

class MockSuspendingNetwork(
    private val server: suspend (Request) -> Boolean,
    private val latency: Long = DEFAULT_LATENCY_MILLIS,
) {
    suspend fun send(request: Request): Boolean? {
        val rng = Random(request.id.hashCode())
        if (rng.nextDouble() < DELIVERY_PROBABILITY) {
            delay(latency)
            return server(request)
        }

        delay(
            rng.nextLong(
                MIN_FAILURE_DELAY_MILLIS,
                MAX_FAILURE_DELAY_MILLIS + 1,
            ),
        )
        return null
    }

    private companion object {
        const val DELIVERY_PROBABILITY = 0.999
        const val MIN_FAILURE_DELAY_MILLIS = 1L
        const val MAX_FAILURE_DELAY_MILLIS = 3L
        const val DEFAULT_LATENCY_MILLIS = 0L
    }
}
