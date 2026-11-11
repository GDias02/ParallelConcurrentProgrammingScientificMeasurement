description = "Shared scientific test runner"

dependencies {
    implementation(project(":experiments"))
}

tasks.register<JavaExec>("runExperiment") {
    group = "experiment-runner"
    description= "Runs the experiment for with given params: latency (Int), requestsPerSecond(Int), howLongShouldTheExperimentRunInSeconds(Int), seed(Int) for random reproducibility"
    classpath = sourceSets.main.get().runtimeClasspath
    mainClass.set("scientificmeasurement.testrunner.ScientificTestRunnerProject")
}

// ./gradlew :scientific-test-runner:runExperiment --args="fork-join-threads 10 100 60 42"
