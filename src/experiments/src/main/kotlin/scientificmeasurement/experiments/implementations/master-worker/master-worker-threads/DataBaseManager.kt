package scientificmeasurement.masterworkerthreads

import org.jctools.queues.MpscArrayQueue
import scientificmeasurement.db.entity.RequestResponseMetric
import scientificmeasurement.db.repositories.RequestResponseMetricRepository
import java.util.concurrent.BlockingQueue
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicBoolean

class DataBaseManager(
    private val chunkSize: Int = 1_000,
) {
    private val metrics: BlockingQueue<Message> = LinkedBlockingQueue(minOf(chunkSize, 500))
    // private val channel: MpscArrayQueue<Message>  = MpscArrayQueue(minOf(chunkSize, 500)) // JCTool version

    fun submit(metric: RequestResponseMetric) {
        metrics.put(Message.Metric(metric))
        // channel.offer(Message.Metric(metric)) // JCTool
    }

    fun run() {
        RequestResponseMetricRepository().use { repository ->
            repository.openBatch(chunkSize).use { batch ->
                while (true) {
                    when (val message = metrics.take()) {
                        Message.Close -> break
                        is Message.Metric -> batch.save(message.value)
                    }

                    // If JCTools is needed | ONLY ONE THREAD CAN RUN run()
                    // val msg = channel.poll()
                    // if (msg == null) {
                    //     Thread.onSpinWait()
                    //     continue
                    // }

                }
            }
        }
    }

    private val closed = AtomicBoolean(false)

    // Idempotent: a second Close would only sit in the queue (nobody reads it) and take a slot.
    fun close() {
        if (!closed.compareAndSet(false, true)) return
        metrics.put(Message.Close)
        // channel.offer(Message.Close) // JCTool version
    }

    private sealed interface Message {
        data class Metric(val value: RequestResponseMetric) : Message
        data object Close : Message
    }
}