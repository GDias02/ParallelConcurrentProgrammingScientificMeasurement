description = "Aggregate module for the experiment implementations"

dependencies {
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.10.2")
    implementation("org.jctools:jctools-core:4.0.7") // For better concurrency primitives
    implementation(project(":request-generator"))
    implementation(project(":db"))
    implementation(project(":mock-server"))
}
