package scientificmeasurement.mockserver.standard

import kotlin.random.Random
import scientificmeasurement.requestgenerator.Request

class MockNetwork(
    private val server: (Request) -> Boolean,
    private val latency: Long = DEFAULT_LATENCY_MILLIS,
) {
    fun send(request: Request): Boolean? {
        val rng = Random(request.id.hashCode())
        if (rng.nextDouble() < DELIVERY_PROBABILITY) {
            Thread.sleep(latency)
            return server(request)
        }

        Thread.sleep(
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
