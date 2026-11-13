plugins {
    // Pin the Kotlin Compiler version to 2.4.21
    kotlin("jvm") version "2.4.21" apply false
}

allprojects {
    repositories {
        mavenCentral()
    }
}

// Sweep heap sizes from the CLI: ./gradlew bench -PbenchHeapMb=4096
val benchHeapMb = (findProperty("benchHeapMb") as String?)?.toInt() ?: 4096
val benchYoungMb = benchHeapMb / 3
val benchCpus = (findProperty("benchCpus") as String?) ?: "4"

val myJvmArgs = listOf(
    // Collector: exactly one, never left to ergonomics
    "-XX:+UseG1GC",
    "-XX:ParallelGCThreads=$benchCpus",
    "-XX:-UseAdaptiveSizePolicy",     // don't let the GC resize generations
    "-Xmn${benchYoungMb}m",           // fixed young generation

    // Not a good a idea to commit heap upfront if I'm trying to measure memmory consumption
    //"-XX:+AlwaysPreTouch", // Heap: committed up front, never resized
    "-XX:ActiveProcessorCount=$benchCpus", 

    // Remove locale/encoding/timezone differences between machines
    "-Dfile.encoding=UTF-8",
    "-Duser.timezone=UTC",
    "-Duser.language=en",
    "-Duser.country=US",

    // Verification: check these in the output
    "-XX:+PrintCommandLineFlags",
    "-Xlog:gc:stdout",

)


subprojects {
    apply(plugin = "org.jetbrains.kotlin.jvm")

    extensions.configure<org.jetbrains.kotlin.gradle.dsl.KotlinJvmProjectExtension> {
        // Enforce JVM target version 25
        jvmToolchain(25)
    }

    tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile> {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_25)
            allWarningsAsErrors.set(false) 
        }
    }

    // Applies to every JVM code
    tasks.withType<JavaExec>().configureEach {
        minHeapSize = "${benchHeapMb}m"
        maxHeapSize = "${benchHeapMb}m"   // -Xms == -Xmx
        jvmArgs(myJvmArgs)
        // Neutralize flags injected from the environment
        environment("JAVA_TOOL_OPTIONS", "")
        environment("JDK_JAVA_OPTIONS", "")

        doFirst {
            println("Configured JVM arguments: $myJvmArgs")
        }
    }

    // Reproducible build artifacts, not that relevant
    tasks.withType<AbstractArchiveTask>().configureEach {
        isPreserveFileTimestamps = false
        isReproducibleFileOrder = true
    }
}