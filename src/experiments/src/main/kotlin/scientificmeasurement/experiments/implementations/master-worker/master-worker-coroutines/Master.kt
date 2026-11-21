package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import scientificmeasurement.mockserver.MockHttpClientFactory

class Master (
    private val runId: Long,
    private val rps : Int = 100,
    private val t : Int = 60,
    private val seed: Int,
    private val latency: Long,
){

    suspend fun run(scope: CoroutineScope, startTime: Long) {
        val numberOfWorkers = Runtime.getRuntime().availableProcessors()
        val chunkSize = rps.toDouble() / numberOfWorkers
        val client = MockHttpClientFactory.newSuspendingClient(latency)
        val dbManager = DatabaseManager(maxOf(chunkSize.toInt(), 1_000))
        val databaseJob = dbManager.run(scope)

        val workers = (0 until numberOfWorkers).map { workerIndex ->
            
            scope.launch {
                Worker(
                    runId,
                    rps = chunkSize,
                    t = t,
                    seed = seed + workerIndex,
                    client = client,
                    dbManager = dbManager,
                ).run(this, startTime)
            }
        }

        workers.joinAll()
        dbManager.chan.close()
        databaseJob.join()
    }

}