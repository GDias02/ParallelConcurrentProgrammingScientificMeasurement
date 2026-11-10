rootProject.name = "concurrency-benchmarks"

// Core shared libraries
include(":mock-server")
include(":db")
include(":scientific-data-writer")

// The 6 experimental systems
include(":fork-join-virtual-threads")
include(":fork-join-threads")
include(":fork-join-coroutines")
include(":master-worker-threads")
include(":master-worker-virtual-threads")
include(":master-worker-coroutines")

listOf(
    "mock-server",
    "db",
    "scientific-data-writer",
    "fork-join-virtual-threads",
    "fork-join-threads",
    "fork-join-coroutines",
    "master-worker-threads",
    "master-worker-virtual-threads",
    "master-worker-coroutines",
).forEach { projectName ->
    project(":$projectName").projectDir = file("src/$projectName")
}