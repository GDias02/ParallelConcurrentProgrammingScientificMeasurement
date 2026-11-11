description = "Shared mock server for benchmark workloads"

dependencies {
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.10.2")
    implementation(project(":request-generator"))
}
