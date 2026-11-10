rootProject.name = "concurrency-benchmarks"

// Core shared libraries
include(":mock-server")
include(":db")
include(":scientific-data-writer")

// The 6 experimental systems
include(":virtual-threads-fork-join")
include(":threads-fork-join")
include(":coroutines-fork-join")
include(":threads-master-worker")
include(":virtual-threads-master-worker")
include(":coroutines-master-worker")

listOf(
    "mock-server",
    "db",
    "scientific-data-writer",
    "virtual-threads-fork-join",
    "threads-fork-join",
    "coroutines-fork-join",
    "threads-master-worker",
    "virtual-threads-master-worker",
    "coroutines-master-worker",
).forEach { projectName ->
    project(":$projectName").projectDir = file("src/$projectName")
}