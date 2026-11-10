package scientificmeasurement.db.schema

import java.nio.file.Files
import java.nio.file.Path
import java.sql.Connection
import java.sql.DriverManager

object DatabaseConnection {
    fun open(jdbcUrl: String): Connection {
        if (jdbcUrl == DEFAULT_JDBC_URL) {
            Files.createDirectories(Path.of("./db"))
        }
        return DriverManager.getConnection(jdbcUrl)
    }

    const val DEFAULT_JDBC_URL = "jdbc:sqlite:./db/scientificmeasurement.db"
}
