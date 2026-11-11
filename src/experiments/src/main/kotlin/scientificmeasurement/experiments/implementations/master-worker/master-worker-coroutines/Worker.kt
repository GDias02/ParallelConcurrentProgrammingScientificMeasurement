package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.mockserver.MockHttpClientFactory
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

    suspend fun run(scope: CoroutineScope) {
        val rand = Random(seed)
        val generator = RequestGenerator(rand).generate().iterator()
        paceLoop(rps, t){ i ->
            val req = generator.next() // The sequence is infinite, there's always a next
                                    // needs to be created by worker for thread safety porpuses

            val t0 = System.nanoTime() // For thread startup latency
            scope.launch { 
                val threadStartupLatency = System.nanoTime() - t0

                val t1 = System.nanoTime()
                val successful = client.send(req)
                val responseTime = System.nanoTime() - t1
            
                val metric = RequestResponseMetric(
                    runId,
                    threadStartupLatency,
                    responseTime,
                    delivered = successful != null,
                    successful = successful != null && successful,
                    req.method
                )    
                
                dbManager.chan.send(metric)
            }
            
        }
    }
    
    private suspend fun paceLoop(ratePerSec: Double, durationSec: Int, call: (i : Long) -> Unit) {
        val t0 = System.nanoTime()
        val durationNanoSec = durationSec.toLong() * 1_000_000_000L
        val maxCalls = (ratePerSec * durationSec).toLong()
        val nsPerReq = 1_000_000_000.0 / ratePerSec // Waiting time per request (nano seconds in a second) / ratePerSec
        var i = 0L
        while (i < maxCalls && System.nanoTime() < t0 + durationNanoSec) {
            val now = System.nanoTime()
            val callsThatShouldHaveBeenDoneByNow = minOf(maxCalls, ((now - t0)/nsPerReq).toLong()+ 1)
            while (i < callsThatShouldHaveBeenDoneByNow) {
                call(i)
                i++
            }

            delay(1)
        }
    }
}