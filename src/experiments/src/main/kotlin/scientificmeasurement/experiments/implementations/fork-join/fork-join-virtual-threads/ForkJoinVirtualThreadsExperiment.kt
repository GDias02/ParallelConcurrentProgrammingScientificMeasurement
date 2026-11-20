package scientificmeasurement.forkjoinvirtualthreads

import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.ForkJoin

class ForkJoinVirtualThreadsExperiment : ForkJoin {
    override fun getName(): String = "fork-join-virtual-threads"

    override fun run(params: ExperimentParams) {
        throw Error("NOT IMPLEMENTED")
    }
}
