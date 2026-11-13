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
    fun run() {
        val numberOfWorkers = Runtime.getRuntime().availableProcessors()
        val workerRps = rps.toDouble() / numberOfWorkers
        val workerExecutor = Executors.newVirtualThreadPerTaskExecutor()
        val requestExecutor = Executors.newVirtualThreadPerTaskExecutor()
        val databaseManager = DataBaseManager(maxOf(workerRps.toInt(), 1_000))
        val databaseExecutor = Executors.newSingleThreadExecutor()

        try {
            val databaseTask = databaseExecutor.submit { databaseManager.run() }
            val client = MockHttpClientFactory.newClient(latency)
            val workerJobs = mutableListOf<Pair<Future<*>, Worker>>()

            repeat(numberOfWorkers) { workerIndex ->
                val worker = Worker(
                    runId = runId,
                    rps = workerRps,
                    duration = duration,
                    seed = seed + workerIndex,
                    client = client,
                    databaseManager = databaseManager,
                    requestExecutor = requestExecutor,
                )
                workerJobs += workerExecutor.submit(worker) to worker
            }

            workerJobs.forEach { (job, worker) ->
                job.get()
                worker.awaitRequests()
            }
            databaseManager.close()
            databaseTask.get()
        } finally {
            databaseManager.close()
            workerExecutor.shutdown()
            requestExecutor.shutdown()
            databaseExecutor.shutdown()
            workerExecutor.awaitTermination(Long.MAX_VALUE, TimeUnit.NANOSECONDS)
            requestExecutor.awaitTermination(Long.MAX_VALUE, TimeUnit.NANOSECONDS)
            databaseExecutor.awaitTermination(Long.MAX_VALUE, TimeUnit.NANOSECONDS)
        }
    }
}
