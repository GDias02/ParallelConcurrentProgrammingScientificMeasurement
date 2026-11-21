package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.experiments.implementations.Pacer
import scientificmeasurement.mockserver.suspending.MockSuspendingHttpClient
import kotlin.random.Random
import scientificmeasurement.requestgenerator.RequestGenerator


/**
 * A Coroutine Worker Thread
 * 
 * launches rps requests per second
 * it 
 * launches a thread per request,
 * 
 * 
 * it keeps this process for t seconds
 * 
 */
class Worker (
    private val runId: Long,
    private val rps : Double = 25.0,
    private val t : Int = 60,
    private val seed : Int,
    private val client: MockSuspendingHttpClient,
    private val dbManager : DatabaseManager
) {

    suspend fun run(scope: CoroutineScope, startTime : Long) {
        val generator = RequestGenerator(Random(seed)).generate().iterator()
        Pacer.suspendingPaceLoop(rps, startTime, t){ i ->
            val req = generator.next() // The sequence is infinite, there's always a next
                                    // needs to be created by worker for thread safety porpuses

            val startTime = System.nanoTime() // For thread startup latency
            scope.launch { 
                val threadStartupLatency = System.nanoTime() - startTime

                val requestStart = System.nanoTime()
                val successful = client.send(req)
                val responseTime = System.nanoTime() - requestStart
            
                dbManager.chan.send(
                    RequestResponseMetric(
                    runId,
                    startTime = startTime,
                    threadStartupLatency,
                    responseTime,
                    delivered = successful != null,
                    successful = successful != null && successful,
                    req.method
                    )
                )
            }
        }
    }

}