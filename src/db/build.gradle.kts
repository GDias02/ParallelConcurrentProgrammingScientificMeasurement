description = "Shared database access library"

dependencies {
    implementation("org.xerial:sqlite-jdbc:3.47.2.0")
    testImplementation(kotlin("test"))
}

tasks.test {
    useJUnitPlatform()
}

tasks.register<JavaExec>("initializeSchema") {
    group = "database"
    description = "Creates the SQLite database schema if it does not exist."
    classpath = sourceSets.main.get().runtimeClasspath
    mainClass.set("scientificmeasurement.db.schema.SchemaInitializer")
    workingDir(rootProject.projectDir)
}
