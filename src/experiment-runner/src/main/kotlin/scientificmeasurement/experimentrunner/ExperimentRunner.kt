package scientificmeasurement.experimentrunner

import scientificmeasurement.experiments.Experiment
import scientificmeasurement.experiments.ExperimentParams
import scientificmeasurement.forkjoincoroutines.ForkJoinCoroutinesExperiment
import scientificmeasurement.forkjointhreads.ForkJoinThreadsExperiment
import scientificmeasurement.forkjoinvirtualthreads.ForkJoinVirtualThreadsExperiment
import scientificmeasurement.masterworkercoroutines.MasterWorkerCoroutinesExperiment
import scientificmeasurement.masterworkerthreads.MasterWorkerThreadsExperiment
import scientificmeasurement.masterworkervirtualthreads.MasterWorkerVirtualThreadsExperiment
import java.lang.management.ManagementFactory
import java.nio.file.Files
import java.nio.file.Path
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit


object ExperimentRunner {
    @JvmStatic
    fun main(args: Array<String>) {
        val watchdog = Executors.newSingleThreadScheduledExecutor { r ->
            Thread(r, "experiment-watchdog").apply {
                isDaemon = true
            }
        }

        watchdog.schedule({
            System.err.println("TIMEOUT: Experiment exceeded 2 minutes. Terminating JVM.")
            Runtime.getRuntime().halt(1)
        }, 2, TimeUnit.MINUTES)

        try {
            require(args.size == ExperimentParams.numOfExperimentParams()) {
                "Invalid arguments. Run with: ExperimentRunner " +
                        "<experiment> <latency> <rps> <timeInterval> <seed>. " +
                        "Example: ./gradlew :experiment-runner:runExperiment " +
                        "--args=\"fork-join-threads 10 100 60 42\""
            }

            println("PID=" + ProcessHandle.current().pid())
            writePid()
            Thread.sleep(500)

            println("Arguments: ${args.contentToString()}")
            println("Available CPUs: ${Runtime.getRuntime().availableProcessors()}")
            println("JVM flags: ${ManagementFactory.getRuntimeMXBean().inputArguments}")

            val params = getParams(args)
            val experiment = getExperiment(params.name)

            println("Running experiment $params.name with latency: ${params.latency}; rps: ${params.rps}; timeInterval: ${params.timeInterval}; seed: ${params.seed}")

            experiment.run(params)

            println("Ending experiment")
            clearPid()

            println("[Done] - Experiment Ran Successfully")
        } finally {
            watchdog.shutdownNow()
        }
    }

    private fun getParams(args: Array<String>): ExperimentParams {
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
            "fork-join-threads" -> ForkJoinThreadsExperiment()
            "fork-join-virtual-threads" -> ForkJoinVirtualThreadsExperiment()
            "fork-join-coroutines" -> ForkJoinCoroutinesExperiment()
            "master-worker-threads" -> MasterWorkerThreadsExperiment()
            "master-worker-virtual-threads" -> MasterWorkerVirtualThreadsExperiment()
            "master-worker-coroutines" -> MasterWorkerCoroutinesExperiment()
            else -> throw IllegalArgumentException("Unknown experiment module: '$name'")
        }
    }
    
    private fun writePid() {
        Files.writeString(
            Path.of("benchmark.pid"),
            ProcessHandle.current().pid().toString()
        )
    }

    private fun clearPid() {
        Files.writeString(
            Path.of("benchmark.pid"),
            ""
        )
    }

}
