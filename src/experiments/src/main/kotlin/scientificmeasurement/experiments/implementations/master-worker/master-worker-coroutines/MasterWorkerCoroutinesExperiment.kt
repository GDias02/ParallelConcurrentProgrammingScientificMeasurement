package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.runBlocking
import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.entity.idFromRun
import scientificmeasurement.db.repositories.RunRepository
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.MasterWorker
import java.util.concurrent.ThreadLocalRandom

class MasterWorkerCoroutinesExperiment
: MasterWorker {
    private val concurrencyModel = "master-worker"
    private val concurrencyPrimitive = "coroutines"
    
    override fun getName(): String = "master-worker-coroutines"
    
    override fun run(params : ExperimentParams) {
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

        runBlocking {
            val master = Master(runId, params.rps, params.timeInterval, params.seed, params.latency.toLong())
            
            System.gc() // Runs Garbage Collection Before Experiment
            val start = System.nanoTime()
            master.run(this, start)
            val end = System.nanoTime()

            repository.updateTimes(runId, start, end)
        }
        

    }
} 