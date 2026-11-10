package scientificmeasurement.mockserver

import java.util.concurrent.ThreadLocalRandom
import kotlin.random.Random

class MockNetwork(
    private val server: (Request) -> Boolean,
) {
    fun send(request: Request): Boolean? {
        val rng = Random(request.id.hashCode())
        if (rng.nextDouble() < DELIVERY_PROBABILITY) {
            return server(request)
        }

        Thread.sleep(
            ThreadLocalRandom.current().nextLong(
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
    }
}
