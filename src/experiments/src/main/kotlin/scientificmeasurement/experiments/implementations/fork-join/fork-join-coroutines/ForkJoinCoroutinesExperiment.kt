package scientificmeasurement.forkjoincoroutines

import kotlinx.coroutines.runBlocking
import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.entity.idFromRun
import scientificmeasurement.db.repositories.RunRepository
import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.ForkJoin
import scientificmeasurement.experiments.implementations.`fork-join`.`fork-join-coroutines`.DatabaseManager
import scientificmeasurement.experiments.implementations.`fork-join`.`fork-join-coroutines`.FJRoutine
import scientificmeasurement.mockserver.MockHttpClientFactory
import java.util.concurrent.ThreadLocalRandom
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.ceil

class ForkJoinCoroutinesExperiment : ForkJoin {
    private val concurrencyModel = "fork-join"
    private val concurrencyPrimitive = "coroutines"
    //val nForks = AtomicInteger(0)
    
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
        //nForks.set(numberOfForks(chunkSize, params))
        val nForks = numberOfForks(chunkSize * nCores, params)
        val nForksDone = AtomicInteger(0)
        val dbManager = DatabaseManager(maxOf(chunkSize.toInt(), 1_000))
        runBlocking {
            val dbJob = dbManager.run(this)
            val routine = FJRoutine(
                runId,
                params.rps.toDouble(), 
                nForks,    
                nForksDone,
                chunkSize,    
                params.timeInterval,
                params.seed,
                MockHttpClientFactory.newSuspendingClient(params.latency.toLong()),
                dbManager
            )
            
            System.gc() // Runs Garbage Collection Before Experiment
            val start = System.nanoTime()
            routine.run(this, params, start)
            val end = System.nanoTime()

            repository.updateTimes(runId, start, end)
            dbManager.chan.close()
            dbJob.join()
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
        val iterations = rps / chunksize
        return if (rps % chunksize == 0.0) 
            iterations.toInt() 
            else iterations.toInt() + 1
    }
    

}
