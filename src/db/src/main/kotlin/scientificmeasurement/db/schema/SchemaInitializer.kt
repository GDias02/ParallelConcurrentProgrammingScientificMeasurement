package scientificmeasurement.db.schema

object SchemaInitializer {
    @JvmStatic
    fun main(args: Array<String>) {
        val jdbcUrl = args.firstOrNull() ?: DatabaseConnection.DEFAULT_JDBC_URL
        DatabaseConnection.open(jdbcUrl).use(DatabaseSchema::create)
        println("Database schema initialized: $jdbcUrl")
    }
}
