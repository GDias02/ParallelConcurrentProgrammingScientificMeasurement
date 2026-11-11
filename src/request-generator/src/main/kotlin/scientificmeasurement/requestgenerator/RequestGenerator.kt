package scientificmeasurement.requestgenerator

import kotlin.random.Random

/**
 * Generates requests using only the supplied random source.
 *
 * The random source is intentionally injected so each worker can own its
 * source and reproduce its sequence independently. A Random instance should
 * not be shared by multiple generators.
 * 
 * This random should not be the same that is used by the working thread
 */
class RequestGenerator(
    private val random: Random,
) {
    fun generate(): Sequence<Request> {
        return sequence {
            var id = 1L

            while (true) {
                yield(
                    Request(
                        id = random.nextLong(),
                        method = generateMethod(),
                        params = generateParams(),
                    ),
                )
            }
        }
    }

    private fun generateMethod(): RequestMethod =
        when (random.nextInt(100) + 1) {
            in 1..64 -> RequestMethod.READ
            in 65..89 -> RequestMethod.CREATE
            in 90..94 -> RequestMethod.UPDATE
            else -> RequestMethod.DELETE
        }

    private fun generateParams(): List<RequestParam> {
        val count = when (random.nextInt(100) + 1) {
            in 1..50 -> 0
            in 51..80 -> 1
            in 81..99 -> 2
            else -> random.nextInt(3) + 3
        }

        val availableKeys = parameterKeys.toMutableList()
        return buildList(count) {
            repeat(count) {
                val key = availableKeys.removeAt(random.nextInt(availableKeys.size))
                add(RequestParam(key, generateParamValue(key)))
            }
        }
    }

    private fun generateParamValue(key: String): String =
        when (key) {
            "status" -> choose(statusValues)
            "role" -> choose(roleValues)
            "sort" -> choose(sortValues)
            "name" -> choose(nameValues)
            "category" -> choose(categoryValues)
            "user_id", "resource_id" -> random.nextInt(10_000).plus(1).toString()
            "age" -> random.nextInt(73).plus(18).toString()
            "limit" -> random.nextInt(91).plus(10).toString()
            "offset" -> random.nextInt(1_001).toString()
            "email" -> "user${random.nextInt(10_000).plus(1)}@example.com"
            "username" -> "user_${random.nextInt(10_000).plus(1)}"
            "created_at", "updated_at" -> {
                val month = random.nextInt(12).plus(1)
                val day = random.nextInt(28).plus(1)
                "2026-${month.toString().padStart(2, '0')}-${day.toString().padStart(2, '0')}"
            }
            else -> "value_${random.nextInt(10_000).plus(1)}"
        }

    private fun <T> choose(values: List<T>): T =
        values[random.nextInt(values.size)]

    private companion object {
        val parameterKeys = listOf(
            "user_id",
            "username",
            "email",
            "name",
            "status",
            "age",
            "role",
            "description",
            "category",
            "created_at",
            "updated_at",
            "resource_id",
            "limit",
            "offset",
            "sort",
        )
        val statusValues = listOf("ACTIVE", "INACTIVE", "PENDING", "DELETED")
        val roleValues = listOf("ADMIN", "USER", "MODERATOR")
        val sortValues = listOf("ASC", "DESC")
        val nameValues = listOf("John", "Alice", "Michael", "Sarah", "David")
        val categoryValues = listOf("TECH", "FINANCE", "SPORTS", "HEALTH")
    }
}
