package scientificmeasurement.mockserver

import java.util.concurrent.ThreadLocalRandom

class MockNetwork(
    private val server: (Request) -> Boolean,
    private val random: () -> Double = { ThreadLocalRandom.current().nextDouble() },
) {
    fun send(request: Request): Boolean? {
        if (random() < DELIVERY_PROBABILITY) {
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
