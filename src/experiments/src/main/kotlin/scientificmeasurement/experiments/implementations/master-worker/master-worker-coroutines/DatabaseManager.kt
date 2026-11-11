package scientificmeasurement.masterworkercoroutines

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.db.repositories.RequestResponseMetricRepository

class DatabaseManager (
    private val numberOfWorkers: Int = Runtime.getRuntime().availableProcessors(),
    private val chunk: Int = 1_000,
){
    val chan = Channel<RequestResponseMetric>(capacity = minOf(chunk, 500))

    fun getChan(): Channel<RequestResponseMetric> = chan

    fun run(scope: CoroutineScope) = scope.launch {
        var repository = RequestResponseMetricRepository()
        repository.openBatch(chunk).use { batch -> 
            for (metric in chan) 
                batch.save(metric)
        }
    }
}