"""Run against a local installation: python3 tests/integration.py /path/to/home"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def check(project, home, *tasks, success=True):
    command = [str(ROOT / "gradlew"), "--console=plain", "--configuration-cache", "--configuration-cache-problems=fail", "--no-scan", "-p", str(project),
               f"-Pkomodo.home={home}", *tasks]
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if (result.returncode == 0) != success:
        raise AssertionError(result.stdout)
    return result.stdout


def runtime_tests(project, home):
    source = project / "src/komodoTest/kotlin/ArithmeticTest.kt"
    reports = project / "build/reports/komodoTest"
    shared = project / "src/test/kotlin/example/SharedTest.kt"
    shared.write_text("package example\nimport kotlin.test.*\nclass SharedTest { @Test fun sharedAddition() = assertEquals(3, 1 + 2) }")
    with (project / "build.gradle.kts").open("a") as script:
        script.write('''
dependencies { testImplementation(kotlin("test-junit")) }
tasks.komodoTest {
    sources.from(fileTree("src/test/kotlin") { include("**/SharedTest.kt") })
    frontend.set(providers.gradleProperty("suiteFrontend").orElse("k2"))
    coverage.set(providers.gradleProperty("suiteReports").map(String::toBoolean).orElse(true))
    profiling.set(coverage)
}
''')
    flags = ["check", "-Pkomodo.compatibilityFallback=true"]
    run = check(project, home, *flags)
    assert "TAP version 13" in run and "addsTwoNumbers" in run, run
    assert (project / "build/test-results/test/TEST-example.AnswerTest.xml").is_file()
    assert (project / "build/test-results/test/TEST-example.SharedTest.xml").is_file()
    assert any("sharedAddition" in case.get("name") for case in ET.parse(reports / "results.xml").iter("testcase"))
    substrate = ["komodoTest", "-PsuiteFrontend=substrate"]
    check(project, home, *substrate)
    original = source.read_text()
    source.write_text(original.replace("assertEquals(4,", "assertEquals(5,"))
    failed = check(project, home, *substrate, success=False)
    assert "Reusing configuration cache" in failed and "komodo test exited with 1" in failed, failed
    assert "not ok " in (reports / "results.tap").read_text()
    assert ET.parse(reports / "results.xml").find(".//failure") is not None
    assert "ArithmeticTest.kt" in (reports / "coverage.info").read_text()
    assert any("addsTwoNumbers" in f["root_name"] for f in json.loads((reports / "profile.json").read_text())["profile"])
    source.write_text(original)
    recovered = check(project, home, *substrate, "-PsuiteReports=false")
    assert "ok 1" in recovered, recovered
    assert not (reports / "coverage.info").exists() and not (reports / "profile.json").exists()
    archive = project / "suite.ktir"
    subprocess.run([home / "komodoc", "--frontend", "substrate", "compile", "suite", source, "-o", archive], check=True)
    with (project / "build.gradle.kts").open("a") as script:
        script.write('\nif (providers.gradleProperty("archiveSuite").isPresent) tasks.komodoTest { sources.setFrom("suite.ktir") }\n')
    archived = check(project, home, "komodoTest", "--frontend=substrate", "--coverage", "--profiling", "-ParchiveSuite")
    assert "addsTwoNumbers" in archived and (reports / "coverage.info").is_file(), archived
    source.unlink()
    shared.unlink()
    empty = check(project, home, "komodoTest")
    # Gradle counts deletion of previous outputs as work on the first empty run.
    assert "TAP version 13" not in empty and not (reports / "results.tap").exists(), empty
    skipped = check(project, home, "komodoTest")
    assert ":komodoTest NO-SOURCE" in skipped, skipped


def integration(project, home):
    shutil.copytree(ROOT / "examples/jvm", project, ignore=shutil.ignore_patterns(".gradle", ".kotlin", "build"))
    settings = project / "settings.gradle.kts"
    settings.write_text(settings.read_text().replace('"../.."', '"' + ROOT.as_posix() + '"'))
    with settings.open("a") as script:
        script.write('\nbuildCache { local { directory = file(".gradle/integration-build-cache") } }\n')
    source = project / "src/main/kotlin/Main.kt"
    original = source.read_text()
    extra = source.with_name("Extra.kt")
    extra.write_text("package example\nclass Extra")
    output = check(project, home, "run", "jar", "--build-cache")
    assert "Komodo compile hello-komodo" in output and "Hello from Komodo" in output, output
    repeat = check(project, home, "run", "jar", "--build-cache")
    assert ":compileKotlin UP-TO-DATE" in repeat and "Reusing configuration cache" in repeat, repeat
    source.write_text(original.replace("Hello from Komodo", "Edited application"))
    edited = check(project, home, "run", "jar", "--build-cache")
    assert "Reusing configuration cache" in edited and "Komodo compile hello-komodo" in edited, edited
    assert "Edited application" in edited, edited
    source.write_text(original)
    check(project, home, "clean")
    restored = check(project, home, "run", "jar", "--build-cache")
    assert ":compileKotlin FROM-CACHE" in restored and "Hello from Komodo" in restored, restored
    if os.name == "posix":
        # Keep the actual installation read-only while changing an input in the same distribution path.
        local_home = project.parent / "distribution"
        local_home.mkdir()
        for entry in home.iterdir():
            (local_home / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
        marker = local_home / "integration-input"
        marker.write_text("one")
        first = check(project, local_home, "run", "jar", "--build-cache")
        assert "Komodo compile hello-komodo" in first, first
        marker.write_text("two")
        changed = check(project, local_home, "run", "jar", "--build-cache")
        assert "Reusing configuration cache" in changed and "Komodo compile hello-komodo" in changed, changed
    extra.unlink()
    check(project, home, "jar")
    with zipfile.ZipFile(project / "build/libs/hello-komodo.jar") as jar:
        assert "example/Extra.class" not in jar.namelist()
        assert "META-INF/hello-komodo.kotlin_module" in jar.namelist()
    source.write_text("package example\nfun main() = missingSymbol()")
    failure = check(project, home, "compileKotlin", "-Pkomodo.compatibilityFallback=true", success=False)
    assert "Komodo compile" in failure and "missingSymbol" in failure and "Komodo compatibility fallback" not in failure, failure
    source.write_text(original + '\ninternal fun answer() = 42\n')
    test = project / "src/test/kotlin/example/AnswerTest.kt"
    test.parent.mkdir(parents=True)
    test.write_text("package example\nimport org.junit.Test\nclass AnswerTest { @Test fun readsInternal() = check(answer() == 42) }")
    build = project / "build.gradle.kts"
    with build.open("a") as script:
        script.write('\ndependencies { testImplementation("junit:junit:4.13.2") }\n')
    strict = check(project, home, "test", success=False)
    assert "-Xfriend-paths" in strict, strict
    fallback = check(project, home, "test", "-Pkomodo.compatibilityFallback=true")
    assert "Komodo compatibility fallback" in fallback and "BUILD SUCCESSFUL" in fallback, fallback
    assert (project / "build/test-results/test/TEST-example.AnswerTest.xml").is_file()
    runtime_tests(project, home)
    # Consume Komodo's module metadata across a real Gradle project dependency.
    library = project / "library"
    library_src = library / "src/main/kotlin/Greeting.kt"
    library_src.parent.mkdir(parents=True)
    library_src.write_text('package library\nfun greeting() = "cross-module Komodo"')
    library_build = (ROOT / "examples/jvm/build.gradle.kts").read_text()
    (library / "build.gradle.kts").write_text(library_build.replace('    application\n', '')
                                               .replace("jvmToolchain(25)", 'jvmToolchain(25); compilerOptions.moduleName.set("library")')
                                               .replace('application { mainClass.set("example.MainKt") }', ''))
    with settings.open("a") as script:
        script.write('\ninclude("library")\n')
    with build.open("a") as script:
        script.write('\ndependencies { implementation(project(":library")) }\n')
    source.write_text('package example\nfun main() = println(library.greeting())\ninternal fun answer() = 42')
    multi = check(project, home, "run", "--parallel")
    assert "Komodo compile library" in multi and "cross-module Komodo" in multi, multi

    java = project / "src/main/java/example/JavaGreeting.java"
    java.parent.mkdir(parents=True)
    java.write_text('package example; public class JavaGreeting { public static String text() { return "mixed sources"; } }')
    source.write_text(source.read_text().replace("library.greeting()", "JavaGreeting.text()"))
    mixed = check(project, home, "run", "-Pkomodo.compatibilityFallback=true")
    assert "Komodo compatibility fallback: non-Kotlin" in mixed and "mixed sources" in mixed, mixed
    # Exercise provider-only replacement with a complete, known-good BTA implementation.
    empty = check(project, home, "clean", "compileKotlin", "-Pkomodo.backend=provider", success=False)
    assert "compiler classpath" in empty.lower(), empty
    with build.open("a") as script:
        script.write('\ndependencies { add("komodoBuildTools", "org.jetbrains.kotlin:kotlin-build-tools-impl:2.4.20") }\n')
    with (library / "build.gradle.kts").open("a") as script:
        script.write('\ndependencies { add("komodoBuildTools", "org.jetbrains.kotlin:kotlin-build-tools-impl:2.4.20") }\n')
    provider = check(project, home, "clean", "test", "-Pkomodo.backend=provider", "--no-build-cache")
    reused = check(project, home, "clean", "test", "-Pkomodo.backend=provider", "--no-build-cache")
    assert "Reusing configuration cache" in reused, reused
    assert ":library:compileKotlin\n" in reused and ":compileTestKotlin\n" in reused, reused
    assert ":prepareKomodoBuildTools" not in provider and "BUILD SUCCESSFUL" in provider, provider


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="gradle komodo ") as scratch:
        integration(Path(scratch) / "consumer", Path(sys.argv[1]).resolve(strict=True))
    print("Komodo Gradle integration passed")
