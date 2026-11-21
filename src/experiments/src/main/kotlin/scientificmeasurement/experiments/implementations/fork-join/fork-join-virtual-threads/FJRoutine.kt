package scientificmeasurement.forkjoinvirtualthreads

import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.Pacer
import scientificmeasurement.mockserver.standard.MockHttpClient
import scientificmeasurement.requestgenerator.RequestGenerator
import java.util.concurrent.ExecutorService
import java.util.concurrent.Future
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
    private val dbManager : DatabaseManager,
    private val routineExecService : ExecutorService,
    private val workerExecService : ExecutorService
){
    fun run (params : ExperimentParams, startTime: Long) {
        if (rps <= chunkSize)
            routine(startTime)
        else 
            fork(params, startTime)
    }
    
    
    fun fork(params: ExperimentParams, startTime : Long){
        val rng = Random(seed)
        
        val forkJobs = mutableListOf<Future<*>>()
        forkJobs.add(
        routineExecService.submit {  
            FJRoutine(
                runId,
                chunkSize, 
                nForks,
                nForksDone,
                chunkSize,
                duration,
                rng.nextInt(),
                client,
                dbManager,
                routineExecService,
                workerExecService
                ).run(params, startTime)  
        })

        forkJobs.add(
        routineExecService.submit {  
            FJRoutine(
                runId,
                rps - chunkSize, 
                nForks,
                nForksDone,    
                chunkSize,
                duration,
                rng.nextInt(),
                client,
                dbManager,
                routineExecService,
                workerExecService
                ).run(params, startTime)  
        })
        
        forkJobs.forEach { job ->
            job.get()
        }
    }
    
    fun routine (startTime : Long) {
        val generator = RequestGenerator(Random(seed)).generate().iterator()

        //println("Starting Routine with ${rps}")
        Pacer.paceLoop(rps, startTime, duration){
            val request = generator.next()
            
            val startTime = System.nanoTime()
            workerExecService.submit {  
                val threadStartupLatency = System.nanoTime() - startTime
                
                val requestStart = System.nanoTime()
                val successful = client.send(request)
                val responseTime = System.nanoTime() - requestStart
            
                dbManager.submit(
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
            }

        }
    }
    

}