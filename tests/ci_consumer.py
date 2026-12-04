"""Apply the staged plugin in a standalone JVM project using public CI dependencies."""
from pathlib import Path
import tempfile
import subprocess

ROOT = Path(__file__).resolve().parents[1]
repo = (ROOT / "build/staging-repository").as_uri()
with tempfile.TemporaryDirectory(prefix="plugin-consumer-") as tmp:
    project = Path(tmp)
    (project / "settings.gradle.kts").write_text(f'''pluginManagement {{
    repositories {{
        exclusiveContent {{
            forRepository {{ maven {{ url = uri("{repo}") }} }}
            filter {{ includeGroup("dev.elide.komodo"); includeGroup("dev.elide.komodo.jvm") }}
        }}
        mavenCentral()
        maven {{ url = uri("https://maven-central.storage-download.googleapis.com/maven2/") }}
    }}
}}
rootProject.name = "consumer"
''')
    (project / "build.gradle.kts").write_text('''plugins {
    id("dev.elide.komodo.jvm") version "0.0.0-ci"
    application
}
repositories {
    mavenCentral()
    maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2/") }
}
dependencies { add("komodoBuildTools", "org.jetbrains.kotlin:kotlin-build-tools-impl:2.4.20") }
application { mainClass.set("MainKt") }
''')
    source = project / "src/main/kotlin/Main.kt"
    source.parent.mkdir(parents=True)
    args = [ROOT / "gradlew", "-p", project, "--no-scan", "--configuration-cache",
            "--configuration-cache-problems=fail", "-Pkomodo.backend=provider", "run", "check"]
    for message in ("first compile", "edited compile"):
        source.write_text(f'fun main() = println("{message}")')
        run = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(run.stdout)
        run.check_returncode()
        assert message in run.stdout and ":komodoTest NO-SOURCE" in run.stdout
        if message == "edited compile":
            assert "Reusing configuration cache" in run.stdout
