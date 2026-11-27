package scientificmeasurement.masterworkervirtualthreads

import scientificmeasurement.mockserver.MockHttpClientFactory
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.TimeUnit

class Master(
    private val runId: Long,
    private val rps: Int,
    private val duration: Int,
    private val seed: Int,
    private val latency: Long,
) {
    fun run(startTime : Long) {
        val numberOfWorkers = Runtime.getRuntime().availableProcessors()
        val workerRps = rps.toDouble() / numberOfWorkers
        val workerExecutor = Executors.newVirtualThreadPerTaskExecutor()
        val requestExecutor = Executors.newVirtualThreadPerTaskExecutor()
        val databaseManager = DataBaseManager(maxOf(workerRps.toInt(), 1_000))
            
        try {
            val databaseTask = Thread.startVirtualThread { databaseManager.run() }
            val client = MockHttpClientFactory.newClient(latency)
            val workerJobs = mutableListOf<Future<*>>()

            repeat(numberOfWorkers) { workerIndex ->
                val worker = Worker(
                    runId = runId,
                    rps = workerRps,
                    duration = duration,
                    seed = seed + workerIndex,
                    client = client,
                    databaseManager = databaseManager,
                    requestExecutor = requestExecutor,
                    startTime
                )
                workerJobs.add(workerExecutor.submit(worker))
            }

            workerJobs.forEach { job ->
                job.get()
            }

            // Wait for in-flight requests before closing the DB manager; otherwise late
            // tasks block forever on the full metrics queue.
            requestExecutor.shutdown()
            if (!requestExecutor.awaitTermination(20, TimeUnit.SECONDS)) {
                System.err.println("WARNING: request tasks did not finish within 1 minute")
            }

            databaseManager.close()
            databaseTask.join()
        } finally {
            requestExecutor.shutdownNow()
            databaseManager.close()
            workerExecutor.shutdown()
            requestExecutor.shutdown()
        }
    }
}
