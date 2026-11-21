package scientificmeasurement.masterworkervirtualthreads

import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.MasterWorker
import scientificmeasurement.db.entity.Run
import scientificmeasurement.db.entity.idFromRun
import scientificmeasurement.db.repositories.RunRepository
import java.util.concurrent.ThreadLocalRandom

class MasterWorkerVirtualThreadsExperiment : MasterWorker {
    private val concurrencyModel = "master-worker"
    private val concurrencyPrimitive = "virtual-threads"

    override fun getName(): String = "master-worker-virtual-threads"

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
        val master = Master( runId, params.rps, params.timeInterval, params.seed, params.latency.toLong(),)

        System.gc() 
        val start = System.nanoTime()
        master.run(start)
        val end = System.nanoTime()

        repository.updateTimes(runId, start, end)
    }
}
