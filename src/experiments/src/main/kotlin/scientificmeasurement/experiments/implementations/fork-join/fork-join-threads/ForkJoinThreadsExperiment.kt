package scientificmeasurement.forkjointhreads

import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.experiments.implementations.ForkJoin

class ForkJoinThreadsExperiment : ForkJoin {
    override fun getName(): String = "fork-join-threads"

    override fun run(params: ExperimentParams) {
        throw Error("NOT IMPLEMENTED")
    }
}
