package scientificmeasurement.experiments.implementations

import kotlinx.coroutines.delay

object Pacer {
        
    suspend fun suspendingPaceLoop(ratePerSec: Double, durationSec: Int, call: (i : Long) -> Unit) {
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
    
    fun paceLoop(ratePerSec: Double, durationSec: Int, call: (i : Long) -> Unit) {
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

            Thread.sleep(1)
        }
    } 
}