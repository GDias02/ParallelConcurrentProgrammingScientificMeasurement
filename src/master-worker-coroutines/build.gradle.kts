description = "Master-worker Kotlin coroutines benchmark"

dependencies {
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.10.2")
    implementation(project(":request-generator"))
    implementation(project(":db"))
    implementation(project(":mock-server"))
}
