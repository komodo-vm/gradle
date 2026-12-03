plugins {
    `java-gradle-plugin`
    `maven-publish`
}

group = "dev.elide.komodo"
version = providers.gradleProperty("releaseVersion").getOrElse("0.1.0-SNAPSHOT")

repositories { mavenCentral() }

val kgpVersion = "2.4.20"
val adapter = sourceSets.create("adapter")
dependencies {
    implementation("org.jetbrains.kotlin:kotlin-gradle-plugin:$kgpVersion")
    add(adapter.compileOnlyConfigurationName, "org.jetbrains.kotlin:kotlin-build-tools-impl:$kgpVersion")
    add(adapter.compileOnlyConfigurationName, "org.jetbrains.kotlin:kotlin-stdlib:$kgpVersion")
}

tasks.withType<JavaCompile>().configureEach { options.release.set(17) }
java { targetCompatibility = JavaVersion.VERSION_17 }

val adapterJar = tasks.register<Jar>("adapterJar") {
    archiveFileName.set("komodo-bta.jar")
    from(adapter.output)
}
tasks.processResources { from(adapterJar) }

gradlePlugin {
    plugins.create("komodoJvm") {
        id = "dev.elide.komodo.jvm"
        implementationClass = "dev.elide.komodo.gradle.KomodoJvmPlugin"
        displayName = "Komodo Kotlin/JVM"
        description = "Run Kotlin/JVM compilations through Komodo with the Kotlin Gradle Plugin."
    }
}

publishing {
    repositories {
        maven {
            name = "staging"
            url = uri(layout.buildDirectory.dir("staging-repository"))
        }
    }
}
