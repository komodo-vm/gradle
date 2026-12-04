# Komodo for Gradle

Apply `dev.elide.komodo.jvm` in Kotlin/JVM projects. The Gradle plugin comes from Elide's Maven repository. The compiler and runtime are a separate licensed download. Your workspace administrator supplies a plugin version, a Komodo release version, and a SHA-256 checksum for each supported host.

## Install the plugin

Add the following to the consuming build's `settings.gradle.kts`. The two groups cover the plugin marker and its implementation. Public Kotlin dependencies resolve through Maven Central.

```kotlin
pluginManagement {
    repositories {
        exclusiveContent {
            forRepository { maven { url = uri("https://maven.elide.dev") } }
            filter {
                includeGroup("dev.elide.komodo.jvm")
                includeGroup("dev.elide.komodo")
            }
        }
        mavenCentral()
        gradlePluginPortal()
    }
}
```

For a Kotlin-only JVM module, use the following in `build.gradle.kts` with the published plugin version. The plugin applies Kotlin/JVM and provides its usual `kotlin {}` DSL.

```kotlin
plugins {
    id("dev.elide.komodo.jvm") version "<published-plugin-version>"
}
repositories { mavenCentral() }
kotlin { jvmToolchain(25) }

// This module uses ordinary Kotlin sources and has no script definitions.
configurations.matching { it.name.startsWith("kotlinCompilerPluginClasspath") }.configureEach {
    exclude(group = "org.jetbrains.kotlin", module = "kotlin-scripting-compiler-embeddable")
}
```

KGP adds the scripting compiler plugin by default. Projects using scripting should keep that dependency and set `komodo.compatibilityFallback=true` to allow stock Kotlin for unsupported requests. The task reports when it uses fallback. See the [runnable example](examples/jvm/build.gradle.kts).

## Activate and use a distribution

Pin the release and platform checksum in the consuming build's `gradle.properties`. Add a checksum for each host you use; only the current host is fetched. Recognized keys are `linux_x86_64`, `linux_aarch64`, `macos_x86_64` and `macos_aarch64`. Availability depends on the release.

```properties
komodo.version=<licensed-release-version>
komodo.sha256.linux_x86_64=<64-character-lowercase-sha256>
```

Run the following on Linux or macOS with Python 3.8+ and the JDK required by your distribution. For a multi-module build use the task path of a module applying the plugin, for example `:app:komodoLogin`.

```sh
./gradlew komodoLogin
./gradlew build
```

Approve the device in your licensed Elide Cloud workspace. Users already signed in through the Komodo Bazel helper can reuse their session. The first compilation or runtime test installs the verified distribution under `GRADLE_USER_HOME/caches/komodo/distributions`. To prewarm it explicitly, run `./gradlew installKomodo`. Subsequent builds can reuse it with `--offline`.

- **CI** can set `KOMODO_CREDENTIAL_HELPER` to an executable provided by the organization. It follows the Bazel credential-helper protocol: `get` reads a JSON object with `uri` from stdin and returns `{"headers":{"Authorization":["Bearer …"]}}` on stdout. The downloader sends the ticket only to the canonical Elide Cloud artifact URL. Keep helper credentials in the CI secret store and the distribution cache restricted to licensed users.
- **Air-gapped builds** can set `komodo.archive.<platform>` to a local release tarball in user-level Gradle properties. Installation verifies the same pinned checksum.
- **Existing installations** can set `komodo.home` to a directory containing `komodoc`, `komodo` and the adjacent distribution files. This takes precedence over managed installation. Use `komodo.runtimeHome` to override only the test runtime.

`compileKotlin` uses the selected compiler. `test` runs the JVM tests. Releases with native test support can also run suites under `src/komodoTest/kotlin` with `komodoTest`; `check` includes both.

## Publish the plugin

For a local rehearsal, run `./gradlew build publishAllPublicationsToStagingRepository -PreleaseVersion=<version>`. The Maven layout is written to `build/staging-repository/`.

Release operators publish the same marker and implementation through Elide's S3-compatible Maven origin. Set `systemProp.org.gradle.s3.endpoint` to the Elide R2 write endpoint in user-level Gradle properties. Supply bucket-scoped credentials through `ORG_GRADLE_PROJECT_elideAccessKey` and `ORG_GRADLE_PROJECT_elideSecretKey` in the release environment. Then run the named publication task with an unused release version:

```sh
./gradlew build publishAllPublicationsToElideRepository \
  -PelidePublish=true -PreleaseVersion=<version>
```

Consumers use the HTTPS read URL above. The release job publishes the plugin JAR and Maven metadata; licensed distributions stay in the download service.

Release Please maintains a release PR on `main` from Conventional Commits. Merging the PR creates the version tag and GitHub release, then the CI workflow publishes that tag. Before merging, configure the `maven-release` GitHub environment with the bucket-scoped `PUBLISH_USER` and `PUBLISH_TOKEN` secrets and the `ELIDE_MAVEN_S3_ENDPOINT` variable. The **Publish a released tag** workflow can retry an existing release from `main`; it verifies both Maven publications against the staged files.

PR and push CI validate the plugin, exercise distribution verification with fixtures, and run an independent JVM consumer of the staged plugin. Elide Studio opens automatic release PRs using a short-lived token scoped to this repository. Grant this repository access to the organization Actions secret `ELIDE_STUDIO_PRIVATE_KEY` to enable it. Without the signing key, maintainers run Release Please’s `release-pr` command to open the PR; CI still creates the tag and publishes after merge.
