# Komodo for Gradle

Apply `dev.elide.komodo.jvm` in Kotlin/JVM projects. The Gradle plugin and the Komodo distribution have independent versions. The compiler and runtime require a separate licensed download.

## Install the plugin

To use the plugin before its first Maven release, check out this repository beside your consumer and add `includeBuild("../gradle")` inside the consumer’s `pluginManagement { ... }` block. Apply `id("dev.elide.komodo.jvm")` without a version. Adjust the path to match your checkout. The [example settings](examples/jvm/settings.gradle.kts) use this arrangement with a path relative to the example.

For a published plugin version, add the following to the consuming build's `settings.gradle.kts`. The two groups cover the plugin marker and its implementation. Public Kotlin dependencies resolve through Maven Central.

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
komodo.version=0.3.0
komodo.sha256.linux_x86_64=ea117c7a83e862cac37550c390e6135cd0802db1de475768fc10b4e65ec44895
```

Komodo 0.3.0 is available through licensed Elide Cloud downloads on Linux x86-64. This pin was verified with Gradle 9.6.1 and JDK 25. Managed installation requires Python 3.8+.

Run `./gradlew komodoLogin` and approve the device in your licensed Elide Cloud workspace. In a multi-module build, use the task path of a module applying the plugin, such as `:app:komodoLogin`. Users already signed in through the Komodo Bazel helper can reuse their session.

```sh
./gradlew installKomodo build --configuration-cache
```

The plugin verifies the archive against the pinned SHA-256 and installs it under `GRADLE_USER_HOME/caches/komodo/distributions`. Subsequent builds can reuse it with `--offline`.

The checked-in example pins Komodo 0.3.0. From the repository root on Linux x86-64, run the following with JDK 25 installed.

```sh
./gradlew -p examples/jvm komodoLogin
./gradlew -p examples/jvm --configuration-cache run komodoTest --frontend=substrate --coverage --profiling
```

The example prints `Hello from Komodo` and a passing TAP test. Find the TAP, JUnit XML, LCOV and JSON profile under `examples/jvm/build/reports/komodoTest/`.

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

The **Test pinned Komodo release** workflow runs manually and on version tags. It uses the example’s version and checksum to test the licensed archive with both the included build and a staged Maven consumer. The Elide Studio GitHub App needs read access to the Komodo release repository for this workflow.

PR and push CI validate the plugin, exercise distribution verification with fixtures, and run an independent JVM consumer of the staged plugin. Elide Studio opens automatic release PRs using a short-lived token scoped to this repository. Grant this repository access to the organization Actions secret `ELIDE_STUDIO_PRIVATE_KEY` to enable it. Without the signing key, maintainers run Release Please’s `release-pr` command to open the PR; CI still creates the tag and publishes after merge.
