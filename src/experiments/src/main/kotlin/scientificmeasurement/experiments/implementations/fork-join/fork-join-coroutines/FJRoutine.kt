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
import kotlin.random.Random

class FJRoutine (
    private val runId: Long,
    private val rps: Double,
    val nForks : Int,
    val nForksDone : AtomicInteger,
    private val chunkSize: Double,
    private val duration: Int,
    private val seed: Int,
    private val client: MockHttpClient,
    private val dbManager : DatabaseManager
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
            nForksDone,
            chunkSize,
            duration,
            rng.nextInt(),
            client,
            dbManager
            ).run(this, params)  
        })
        routines.add(scope.launch { 
            FJRoutine(
            runId,
            rps - chunkSize, 
            nForks,
            nForksDone,    
            chunkSize,
            duration,
            rng.nextInt(),
            client,
            dbManager
            ).run(this, params)  
        })
        routines.joinAll()
    }
    
    suspend fun routine(scope : CoroutineScope) {
        val generator = RequestGenerator(Random(seed)).generate().iterator()

        println("Starting Routine with ${rps}")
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
        println("One 'Worker' done")

        if (nForksDone.incrementAndGet() >= nForks) {
            delay(500L)
            dbManager.chan.close()
        } else {
            println("Yollow ${nForksDone.get()}")    
        }
    }
    

    // suspend routineJob()

}