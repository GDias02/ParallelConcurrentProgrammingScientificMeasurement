package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import scientificmeasurement.mockserver.MockHttpClientFactory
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
    private val rps : Double = 25.0,
    private val t : Int = 60,
    private val latency : Long = 0,
    private val seed : Int
) {

    suspend fun run(scope: CoroutineScope) {
        val rand = Random(seed)
        val generator = RequestGenerator(rand).generate().iterator()
        paceLoop(rps, t){
            scope.launch { 
                val req = generator.next() // The sequence is infinite, there's always a next
                val client = MockHttpClientFactory.newSuspendingClient(latency)
                req.
                client.se
            }
        }
    }
    
    private suspend fun paceLoop(ratePerSec: Double, durationSec: Int, call: () -> Unit) {
        val t0 = System.nanoTime()
        val totalCalls = ratePerSec * durationSec
        var i = 0L
        while (i < totalCalls) {
            val t1 = System.nanoTime()
            // call ratePerSecondCalls every ~second
            val interval = minOf(totalCalls, i+ratePerSec)
            while (i < interval) {
                call()
                i++
            }

            if (System.nanoTime() > t0 + durationSec) {
                break
            } else {
                delay(1)
            }
        }
    }
}