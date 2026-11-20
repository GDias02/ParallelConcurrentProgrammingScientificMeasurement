package scientificmeasurement.forkjoincoroutines

import kotlinx.coroutines.runBlocking
import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.entity.idFromRun
import scientificmeasurement.db.repositories.RunRepository
import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.ForkJoin
import scientificmeasurement.experiments.implementations.`fork-join`.`fork-join-coroutines`.FJRoutine
import scientificmeasurement.mockserver.MockHttpClientFactory
import java.util.concurrent.ThreadLocalRandom
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.ceil

class ForkJoinCoroutinesExperiment : ForkJoin {
    private val concurrencyModel = "fork-join"
    private val concurrencyPrimitive = "coroutines"
    
    override fun getName(): String = "fork-join-coroutines"

    override fun run(params: ExperimentParams) {
        val randomFactor = ThreadLocalRandom.current().nextDouble()
        val nCores = Runtime.getRuntime().availableProcessors()

        val runId = idFromRun(randomFactor, getName(), params.latency, nCores, params.rps)
        val run = Run(
            runId,
            0L,
            0L,
            getName(),
            concurrencyPrimitive,
            concurrencyModel,
            params.latency,
            nCores,
            params.rps,
        )

        val repository = RunRepository()
        repository.save(run)

        val chunkSize = defineChunkSize(params)
        runBlocking {
            val routine = FJRoutine(
                runId,
                params.rps.toDouble(), 
                numberOfForks(chunkSize, params),
                chunkSize,    
                params.timeInterval,
                params.seed,
                MockHttpClientFactory.newClient(params.latency.toLong())
            )
            
            System.gc() // Runs Garbage Collection Before Experiment
            val start = System.nanoTime()
            routine.run(this, params)
            val end = System.nanoTime()

            repository.updateTimes(runId, start, end)
        }       

    }
    
    private fun defineChunkSize(params : ExperimentParams) : Double {
        val nCores = Runtime.getRuntime().availableProcessors()
        return ceil(params.rps.toDouble() / nCores).coerceAtLeast(minOf(100.0, params.rps.toDouble()))
    }
    
    private fun numberOfForks(chunksize : Double, params : ExperimentParams) : Int {
        var rps = params.rps.toDouble()
        // var i = 0
        // while (rps > 0) {
        //     rps -= chunksize
        //     i++
        // }
        // return i
        val nForks = rps / chunksize
        return if (rps % chunksize == 0.0) 
            nForks.toInt() 
            else nForks.toInt() + 1
    }
    

}
