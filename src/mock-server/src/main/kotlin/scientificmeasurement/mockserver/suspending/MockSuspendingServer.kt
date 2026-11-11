package scientificmeasurement.mockserver.suspending

import kotlin.random.Random
import kotlinx.coroutines.delay
import scientificmeasurement.requestgenerator.Request
import scientificmeasurement.requestgenerator.RequestMethod

class MockSuspendingServer(
    private val delayRanges: Map<RequestMethod, LongRange> = DEFAULT_DELAY_RANGES,
) {
    init {
        require(delayRanges.keys == RequestMethod.entries.toSet()) {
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

    private fun delayMillis(method: RequestMethod, rng: Random): Long {
        val range = delayRanges.getValue(method)
        return rng.nextLong(range.first, range.last + 1)
    }

    private companion object {
        const val SUCCESS_PROBABILITY = 0.97
        val DEFAULT_DELAY_RANGES = mapOf(
            RequestMethod.READ to (1L..5L),
            RequestMethod.CREATE to (2L..10L),
            RequestMethod.UPDATE to (5L..15L),
            RequestMethod.DELETE to (6L..15L),
        )
    }
}
