"""Test a staged Maven plugin with a release archive or an unpacked distribution."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.0.0-install-test-SNAPSHOT"


def gradle(*args):
    result = subprocess.run([ROOT / "gradlew", "--offline", "--no-scan", "--configuration-cache",
                             "--configuration-cache-problems=fail", *args], cwd=ROOT,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise AssertionError(result.stdout)
    return result.stdout


def prepare_consumer(project):
    gradle("publishAllPublicationsToStagingRepository", "-PreleaseVersion=" + VERSION)
    repo = (ROOT / "build/staging-repository").as_uri()
    shutil.copytree(ROOT / "examples/jvm", project, ignore=shutil.ignore_patterns(".gradle", "build", ".kotlin"))
    (project / "settings.gradle.kts").write_text('''pluginManagement {
    repositories {
        exclusiveContent {
            forRepository { maven { url = uri(%s) } }
            filter { includeGroup("dev.elide.komodo.jvm"); includeGroup("dev.elide.komodo") }
        }
        mavenCentral()
    }
}
rootProject.name = "hello-komodo"
''' % json.dumps(repo))
    build = project / "build.gradle.kts"
    build.write_text(build.read_text().replace('id("dev.elide.komodo.jvm")',
                                               f'id("dev.elide.komodo.jvm") version "{VERSION}"'))


def host():
    os_name = {"Linux": "linux", "Darwin": "macos"}[platform.system()]
    arch = {"arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64"}[platform.machine()]
    return os_name, arch


def install(project, real_home):
    os_name, arch = host()
    bundle_arch = {"x86_64": "amd64", "aarch64": "arm64"}[arch]
    archive = project / "fixture.tar.gz"
    # The fixture launchers exercise the supplied real runtime without copying licensed binaries into tests.
    with archive.open("wb") as out, gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as zipped, \
         tarfile.open(fileobj=zipped, mode="w") as tar:
        for program in ("komodo", "komodoc"):
            data = f'#!/bin/sh\n# {project.parent.name}\nexec {shlex.quote(str(real_home / program))} "$@"\n'.encode()
            entry = tarfile.TarInfo(f"komodo-1.0-smoke-{os_name}-{bundle_arch}/{program}")
            entry.size, entry.mode = len(data), 0o755
            tar.addfile(entry, io.BytesIO(data))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    key = f"{os_name}_{arch}"
    (project / "gradle.properties").write_text(
        f"komodo.version=1.0-smoke\nkomodo.sha256.{key}={digest}\nkomodo.archive.{key}={archive.name}\n")
    args = ["-p", project, "clean", "run", "komodoTest", "--frontend=substrate"]
    cache = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle")) / "caches/komodo/distributions" / digest
    assert not cache.exists(), "A fresh fixture must exercise the cold installation path"
    try:
        first = gradle(*args)
        assert ":installKomodo" in first and "Hello from Komodo" in first and "ok 1" in first, first
        archive.unlink()
        second = gradle(*args)
        assert "Reusing configuration cache" in second and "Hello from Komodo" in second and "ok 1" in second, second
    finally:
        # The random fixture directory name makes this digest private to this invocation.
        if cache.is_dir():
            shutil.rmtree(cache)


def test_release(project, archive, version, sha256):
    # A warm distribution cache can skip reading the supplied archive during installation.
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != sha256:
        raise ValueError("Release archive differs from the supplied SHA-256")
    key = "_".join(host())
    (project / "gradle.properties").write_text(
        f"komodo.version={version}\nkomodo.sha256.{key}={sha256}\n"
        f"komodo.archive.{key}={archive}\nkomodo.compatibilityFallback=false\n")
    args = ["-p", project, "clean", "run", "check", "komodoTest",
            "--frontend=substrate", "--coverage", "--profiling", "--no-build-cache"]
    first = gradle(*args)
    assert "Komodo compile hello-komodo" in first and "Hello from Komodo" in first and "ok 1" in first, first
    source = project / "src/main/kotlin/Main.kt"
    source.write_text(source.read_text().replace("Hello from Komodo", "Edited application"))
    second = gradle(*args)
    for expected in ("Reusing configuration cache", "Komodo compile hello-komodo", "Edited application", "ok 1"):
        assert expected in second, second
    reports = project / "build/reports/komodoTest"
    for name in ("results.tap", "results.xml", "coverage.info", "profile.json"):
        assert (reports / name).stat().st_size > 0, name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("home", type=Path, nargs="?")
    mode.add_argument("--release-archive", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if args.release_archive and not (args.version and args.sha256):
        parser.error("--release-archive requires --version and --sha256 from the distributor")
    with tempfile.TemporaryDirectory(prefix="published komodo ") as scratch:
        project = Path(scratch) / "consumer"
        prepare_consumer(project)
        if args.release_archive:
            test_release(project, args.release_archive.resolve(strict=True), args.version, args.sha256)
        else:
            install(project, args.home.resolve(strict=True))
    print("Published plugin and offline managed installation passed")
