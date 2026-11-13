rootProject.name = "concurrency-benchmarks"

// Core shared libraries
include(":mock-server")
include(":db")
include(":request-generator")
include(":experiment-runner")
include(":experiments")

listOf(
    "mock-server",
    "db",
    "request-generator",
    "experiment-runner",
    "experiments",
).forEach { projectName ->
    project(":$projectName").projectDir = file("src/$projectName")
}