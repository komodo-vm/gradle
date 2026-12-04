plugins {
    `java-gradle-plugin`
    `maven-publish`
}

group = "dev.elide.komodo"
val developmentVersion = providers.fileContents(layout.projectDirectory.file("version.txt")).asText.map { it.trim() + "-SNAPSHOT" }
version = providers.gradleProperty("releaseVersion").orElse(developmentVersion).get()

repositories {
    mavenCentral()
    maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2/") }
}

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
        if (providers.gradleProperty("elidePublish").orNull == "true") {
            require(providers.gradleProperty("releaseVersion").isPresent) { "Supply -PreleaseVersion for Elide publishing" }
            require(!providers.systemProperty("org.gradle.s3.endpoint").orNull.isNullOrBlank()) {
                "Configure the Elide R2 endpoint with -Dorg.gradle.s3.endpoint"
            }
            maven {
                name = "elide"
                url = uri("s3://elide-maven")
                credentials(AwsCredentials::class)
            }
        }
        maven {
            name = "staging"
            url = uri(layout.buildDirectory.dir("staging-repository"))
        }
    }
}
