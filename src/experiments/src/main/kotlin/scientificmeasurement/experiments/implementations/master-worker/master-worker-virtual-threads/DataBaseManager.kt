package scientificmeasurement.masterworkervirtualthreads

import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.db.repositories.RequestResponseMetricRepository
import java.util.concurrent.BlockingQueue
import java.util.concurrent.LinkedBlockingQueue

class DataBaseManager(
    private val chunkSize: Int = 1_000,
) {
    private val metrics: BlockingQueue<Message> =
        LinkedBlockingQueue(minOf(chunkSize, 500))

    fun submit(metric: RequestResponseMetric) {
        metrics.put(Message.Metric(metric))
    }

    fun run() {
        RequestResponseMetricRepository().use { repository ->
            repository.openBatch(chunkSize).use { batch ->
                while (true) {
                    when (val message = metrics.take()) {
                        Message.Close -> break
                        is Message.Metric -> batch.save(message.value)
                    }
                }
            }
        }
    }

    fun close() {
        metrics.put(Message.Close)
    }

    private sealed interface Message {
        data class Metric(val value: RequestResponseMetric) : Message
        data object Close : Message
    }
}
