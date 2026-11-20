package scientificmeasurement.experiments.implementations.`fork-join`.`fork-join-coroutines`

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.ClosedSendChannelException
import kotlinx.coroutines.delay
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.Pacer
import scientificmeasurement.mockserver.standard.MockHttpClient
import scientificmeasurement.requestgenerator.RequestGenerator
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.pow
import kotlin.random.Random

class FJRoutine (
    private val runId: Long,
    private val rps: Double,
    val nForks : Int,
    private val chunkSize: Double,
    private val duration: Int,
    private val seed: Int,
    private val client: MockHttpClient
) {
    
    suspend  fun run (scope: CoroutineScope, params : ExperimentParams) {
        if (rps <= chunkSize)
            routine(scope)
        else 
            fork(scope, params)
    }

    suspend  fun fork(scope: CoroutineScope, params : ExperimentParams) {
        val rng = Random(seed)

        val routines = ArrayList<Job>(2)
        routines.add(scope.launch {
            FJRoutine(
            runId,
            chunkSize, 
            nForks,
            chunkSize,
            duration,
            rng.nextInt(),
            client
            ).run(this, params)  
        })
        routines.add(scope.launch { 
            FJRoutine(
            runId,
            rps - chunkSize, 
            nForks,
            chunkSize,
            duration,
            rng.nextInt(),
            client
            ).run(this, params)  
        })
        routines.joinAll()
    }
    
    suspend fun routine(scope : CoroutineScope) {
        val generator = RequestGenerator(Random(seed)).generate().iterator()
        val dbManager = DatabaseManager(maxOf(nForks * Runtime.getRuntime().availableProcessors(), 1_000)) // This is equal to the user's Rps
        val dbJob = dbManager.run(scope)

        Pacer.suspendingPaceLoop(rps,duration){
            val request = generator.next()
            
            val startTime = System.nanoTime()
            scope.launch { 
                val threadStartupLatency = System.nanoTime() - startTime
                
                val requestStart = System.nanoTime()
                val successful = client.send(request)
                val responseTime = System.nanoTime() - requestStart
            
                val metric = RequestResponseMetric(
                    runId,
                    startTime,
                    threadStartupLatency,
                    responseTime,
                    delivered = successful != null,
                    successful = successful != null && successful,
                    request.method
                )
            
                try {
                    dbManager.chan.send(metric)
                } catch (_: ClosedSendChannelException) {
                    // pass
                }
            }
        }

        delay(10L)
        dbManager.chan.close()
        dbJob.join()
    }
    

    // suspend routineJob()

}