package scientificmeasurement.masterworkerthreads

import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams

class MasterWorkerThreadsProject(
    private val latency : Long = 0L,
    private val reqPerSec : Int = 100
) : Experiment {
    private val concurrencyModel = "Master Worker"
    private val concurrencyPrimitive = "Threads"
    
    override fun getName(): String = "master-worker-threads"
    
    override fun run(params: ExperimentParams) {
        throw Error("NOT IMPLEMENTED")
    }
}