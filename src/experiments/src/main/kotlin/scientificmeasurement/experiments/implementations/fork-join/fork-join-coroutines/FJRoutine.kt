package scientificmeasurement.experiments.implementations.`fork-join`.`fork-join-coroutines`

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.channels.ClosedSendChannelException
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.job
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.Pacer
import scientificmeasurement.mockserver.standard.MockHttpClient
import scientificmeasurement.mockserver.suspending.MockSuspendingHttpClient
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
    private val client: MockSuspendingHttpClient,
    private val dbManager : DatabaseManager
) {
    
    suspend  fun run (scope: CoroutineScope, params : ExperimentParams, startTime : Long) {
        if (rps <= chunkSize)
            routine(scope, startTime)
        else 
            fork(scope, params, startTime)
    }

    suspend  fun fork(scope: CoroutineScope, params : ExperimentParams, startTime : Long) {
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
            ).run(this, params, startTime)  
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
            ).run(this, params, startTime)  
        })
        routines.joinAll()
    }
    
    suspend fun routine(scope : CoroutineScope, startTime : Long) {
        val generator = RequestGenerator(Random(seed)).generate().iterator()
        val scpe = CoroutineScope(SupervisorJob())
        val jobs = mutableListOf(Job)

        //println("Starting Routine with ${rps}")
        Pacer.suspendingPaceLoop(rps, startTime, duration){
            val request = generator.next()
            
            val startTime = System.nanoTime()
            scpe.launch { 
                val threadStartupLatency = System.nanoTime() - startTime
                
                val requestStart = System.nanoTime()
                val successful = client.send(request)
                val responseTime = System.nanoTime() - requestStart
            
                try {
                    dbManager.chan.send(
                        RequestResponseMetric(
                        runId,
                        startTime,
                        threadStartupLatency,
                        responseTime,
                        delivered = successful != null,
                        successful = successful != null && successful,
                        request.method
                        )
                    )
                } catch (_: ClosedSendChannelException) {
                    // pass
                }
            }
        }
        scpe.coroutineContext.job.children.toList().joinAll()
        //println("One 'Worker' done")

        //if (nForksDone.incrementAndGet() >= nForks) {
        //    delay(500L)
        //    dbManager.chan.close()
        //} else {
        //    println("Yollow ${nForksDone.get()}")    
        //}
    }
    

    // suspend routineJob()

}