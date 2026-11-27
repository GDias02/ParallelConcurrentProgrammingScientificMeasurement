package scientificmeasurement.forkjointhreads

import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.entity.idFromRun
import scientificmeasurement.db.repositories.RunRepository
import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.ForkJoin
import scientificmeasurement.forkjoinvirtualthreads.DatabaseManager
import scientificmeasurement.forkjoinvirtualthreads.FJRoutine
import scientificmeasurement.mockserver.MockHttpClientFactory
import java.util.concurrent.Executors
import java.util.concurrent.ThreadLocalRandom
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.ceil

class ForkJoinThreadsExperiment : ForkJoin {
    private val concurrencyModel = "fork-join"
    private val concurrencyPrimitive = "threads"
 
    override fun getName(): String = "fork-join-threads"

    override fun run(params: ExperimentParams) {
        val randomFactor = ThreadLocalRandom.current().nextDouble()
        val nCores = Runtime.getRuntime().availableProcessors()
        val routineExecService = Executors.newCachedThreadPool()
        val workerExecService = Executors.newCachedThreadPool()
        // Dedicated to the per-request tasks so we can wait for all of them to finish
        // (and submit their metrics) before closing the DatabaseManager.
        val requestExecService = Executors.newCachedThreadPool()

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
        try{
            val mainJob = workerExecService.submit {
                val dbJob = Thread.startVirtualThread { dbManager.run()}
                val routine = FJRoutine(
                    runId,
                    params.rps.toDouble(),
                    nForks,
                    nForksDone,
                    chunkSize,
                    params.timeInterval,
                    params.seed,
                    MockHttpClientFactory.newClient(params.latency.toLong()),
                    dbManager,
                    routineExecService,
                    requestExecService
                )

                System.gc() // Runs Garbage Collection Before Experiment
                val start = System.nanoTime()
                routine.run(params, start)
                val end = System.nanoTime()

                // Wait for in-flight requests before closing the DB manager; otherwise late
                // tasks block forever on the full metrics queue and the JVM never exits.
                requestExecService.shutdown()
                if (!requestExecService.awaitTermination(20, TimeUnit.SECONDS)) {
                    System.err.println("WARNING: request tasks did not finish within 1 minute")
                }

                repository.updateTimes(runId, start, end)
                dbManager.close()
                dbJob.join()

            }
            mainJob.get()
        } finally {
            requestExecService.shutdownNow()
            dbManager.close()
            routineExecService.shutdown()
            workerExecService.shutdown()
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
