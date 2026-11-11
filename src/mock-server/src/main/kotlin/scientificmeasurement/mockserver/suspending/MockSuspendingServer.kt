package scientificmeasurement.mockserver.suspending

import kotlin.random.Random
import kotlinx.coroutines.delay
import scientificmeasurement.mockserver.Method
import scientificmeasurement.mockserver.Request

class MockSuspendingServer(
    private val delayRanges: Map<Method, LongRange> = DEFAULT_DELAY_RANGES,
) {
    init {
        require(delayRanges.keys == Method.entries.toSet()) {
            "A delay range must be configured for every request method"
        }
        require(delayRanges.values.all { !it.isEmpty() && it.first >= 0 }) {
            "Delay ranges must be non-empty and non-negative"
        }
    }

    suspend fun handle(request: Request): Boolean {
        val seed = request.id.hashCode()
        val rng = Random(seed)
        delay(delayMillis(request.method, rng))
        return rng.nextDouble() < SUCCESS_PROBABILITY
    }

    private fun delayMillis(method: Method, rng: Random): Long {
        val range = delayRanges.getValue(method)
        return rng.nextLong(range.first, range.last + 1)
    }

    private companion object {
        const val SUCCESS_PROBABILITY = 0.97
        val DEFAULT_DELAY_RANGES = mapOf(
            Method.READ to (1L..5L),
            Method.CREATE to (2L..10L),
            Method.UPDATE to (5L..15L),
            Method.DELETE to (6L..15L),
        )
    }
}
