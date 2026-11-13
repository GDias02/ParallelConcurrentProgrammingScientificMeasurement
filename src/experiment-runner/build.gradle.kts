description = "Shared experiment runner"

dependencies {
    implementation(project(":experiments"))
}

tasks.register<JavaExec>("runExperiment") {
    group = "experiment-runner"
    description= "Runs the experiment for with given params: latency (Int), requestsPerSecond(Int), howLongShouldTheExperimentRunInSeconds(Int), seed(Int) for random reproducibility"
    classpath = sourceSets.main.get().runtimeClasspath
    mainClass.set("scientificmeasurement.experimentrunner.ExperimentRunner")
    workingDir(rootProject.projectDir)
}
