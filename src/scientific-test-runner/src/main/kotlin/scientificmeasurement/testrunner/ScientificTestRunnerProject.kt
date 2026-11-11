package scientificmeasurement.testrunner

import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.forkjoincoroutines.ForkJoinCoroutinesProject
import scientificmeasurement.forkjointhreads.ForkJoinThreadsProject
import scientificmeasurement.forkjoinvirtualthreads.ForkJoinVirtualThreadsProject
import scientificmeasurement.masterworkercoroutines.MasterWorkerCoroutinesProject
import scientificmeasurement.masterworkerthreads.MasterWorkerThreadsProject
import scientificmeasurement.masterworkervirtualthreads.MasterWorkerVirtualThreadsProject


object ScientificTestRunnerProject {
    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size == ExperimentParams.numOfExperimentParams()) {
            "Invalid arguments. Run with: ScientificTestRunnerProject " +
                "<experiment> <latency> <rps> <timeInterval> <seed>. " +
                "Example: ./gradlew :scientific-test-runner:runExperiment " +
                "--args=\"fork-join-threads 10 100 60 42\""
        }
        
        val params = getParams(args)
        val experiment = getExperiment(params.name)
        println("Running experiment $params.name with latency: $params.latency; rps: $params.rps; timeInterval: $params.timeInterval; seed: $params.seed")
        experiment.run(params)
        
    }
    
    
    private fun getParams(args: Array<String>) : ExperimentParams {
        return ExperimentParams(
            args[0],
            args[1].toInt(),
            args[2].toInt(),
            args[3].toInt(),
            args[4].toInt()
        )
    }
    
    private fun getExperiment(name: String): Experiment {
        return when (name) {
            "fork-join-threads" -> ForkJoinThreadsProject()
            "fork-join-virtual-threads" -> ForkJoinVirtualThreadsProject()
            "fork-join-coroutines" -> ForkJoinCoroutinesProject()
            "master-worker-threads" -> MasterWorkerThreadsProject()
            "master-worker-virtual-threads" -> MasterWorkerVirtualThreadsProject()
            "master-worker-coroutines" -> MasterWorkerCoroutinesProject()
            else -> throw IllegalArgumentException("Unknown experiment module: '$name'")
        }
    }

}
