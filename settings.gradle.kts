rootProject.name = "concurrency-benchmarks"

// Core shared libraries
include(":mock-server")
include(":db")
include(":request-generator")
include(":scientific-test-runner")
include(":experiments")

listOf(
    "mock-server",
    "db",
    "request-generator",
    "scientific-test-runner",
    "experiments",
).forEach { projectName ->
    project(":$projectName").projectDir = file("src/$projectName")
}