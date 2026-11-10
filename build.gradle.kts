plugins {
    // Pin the Kotlin Compiler version to 2.4.21
    kotlin("jvm") version "2.4.21" apply false
}

allprojects {
    repositories {
        mavenCentral()
    }
}

subprojects {
    apply(plugin = "org.jetbrains.kotlin.jvm")

    extensions.configure<org.jetbrains.kotlin.gradle.dsl.KotlinJvmProjectExtension> {
        // Enforce JVM target version 25
        jvmToolchain(25)
    }

    tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile> {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_25)
            // Optional: Enable strict mode or extra compiler warnings for scientific rigor
            allWarningsAsErrors.set(false) 
        }
    }
}