plugins {
    id("dev.elide.komodo.jvm")
    application
}

repositories { mavenCentral() }
kotlin { jvmToolchain(25) }
application { mainClass.set("example.MainKt") }

// This module contains ordinary .kt sources and uses no script definitions.
configurations.matching { it.name.startsWith("kotlinCompilerPluginClasspath") }.configureEach {
    exclude(group = "org.jetbrains.kotlin", module = "kotlin-scripting-compiler-embeddable")
}
