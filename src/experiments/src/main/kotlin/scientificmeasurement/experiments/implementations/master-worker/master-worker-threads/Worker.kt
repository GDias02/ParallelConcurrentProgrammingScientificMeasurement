package scientificmeasurement.masterworkerthreads

import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.experiments.implementations.Pacer
import scientificmeasurement.mockserver.standard.MockHttpClient
import scientificmeasurement.requestgenerator.RequestGenerator
import java.util.concurrent.ExecutorService
import java.util.concurrent.Future
import kotlin.random.Random

class Worker(
    private val runId: Long,
    private val rps: Double,
    private val duration: Int,
    private val seed: Int,
    private val client: MockHttpClient,
    private val databaseManager: DataBaseManager,
    private val requestExecutor: ExecutorService,
    private val startTime : Long
) : Runnable {
    // private val requestTasks = mutableListOf<Future<*>>()

    override fun run() {
        val generator = RequestGenerator(Random(seed)).generate().iterator()
        Pacer.paceLoop(rps, startTime,  duration) {
            val request = generator.next()

            val startTime = System.nanoTime()
            val task = requestExecutor.submit {
                val threadStartupLatency = System.nanoTime() - startTime

                val requestStart = System.nanoTime()
                val successful = client.send(request)
                val responseTime = System.nanoTime() - requestStart

                databaseManager.submit(
                    RequestResponseMetric(
                        runId = runId,
                        startTime = startTime,
                        threadStartupLatency = threadStartupLatency,
                        responseTime = responseTime,
                        delivered = successful != null,
                        successful = successful == true,
                        method = request.method,
                    )
                )
            }
            // synchronized(requestTasks) { // I don't believe this is needed
            //     requestTasks += task
            // }
        }
    }

    // fun awaitRequests() {
    //     synchronized(requestTasks) {
    //         requestTasks.toList()
    //     }.forEach { it.get() }
    // }
}