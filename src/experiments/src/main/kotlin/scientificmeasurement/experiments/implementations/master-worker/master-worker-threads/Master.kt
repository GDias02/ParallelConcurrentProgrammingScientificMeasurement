package scientificmeasurement.masterworkerthreads

import scientificmeasurement.mockserver.MockHttpClientFactory
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.Future

class Master(
    private val runId: Long,
    private val rps: Int,
    private val duration: Int,
    private val seed: Int,
    private val latency: Long,
) {
    fun run(startTime : Long) {
        val numberOfWorkers = Runtime.getRuntime().availableProcessors()
        val chunkSize = rps.toDouble() / numberOfWorkers
        val workerExecutor = Executors.newFixedThreadPool(numberOfWorkers)
        val requestExecutor = Executors.newCachedThreadPool() // adequate for IO bound tasks (no virtual threads, though)
        val databaseManager = DataBaseManager(maxOf(chunkSize.toInt(), 1_000))
        val databaseExecutor = Executors.newSingleThreadExecutor()

        try {
            val databaseTask = databaseExecutor.submit { databaseManager.run() }
            val client = MockHttpClientFactory.newClient(latency)
            val workerJobs = mutableListOf<Future<*>>()

            repeat(numberOfWorkers) { workerIndex ->
                val worker = Worker(
                    runId = runId,
                    rps = chunkSize,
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
            databaseManager.close()
            databaseTask.get()
        } finally {
            databaseManager.close()
            workerExecutor.shutdown()
            requestExecutor.shutdown()
            databaseExecutor.shutdown()
            //databaseExecutor.awaitTermination(duration.toLong()/3, java.util.concurrent.TimeUnit.SECONDS) // The only important executor to wait for
        }
    }

}