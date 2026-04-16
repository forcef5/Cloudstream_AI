// Root build file for all CloudStream providers in this repo.
buildscript {
    repositories {
        google()
        mavenCentral()
        maven("https://jitpack.io")
    }

    dependencies {
        classpath("com.android.tools.build:gradle:8.7.2")
        // Cloudstream Gradle plugin – builds .cs3 files and wires the CS SDK.
        classpath("com.github.recloudstream:gradle:-SNAPSHOT")
        classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.0.21")
    }
}

allprojects {
    repositories {
        google()
        mavenCentral()
        maven("https://jitpack.io")
    }
}

// Task that copies every module's built .cs3 into /build/cs3/.
tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}
