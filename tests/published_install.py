"""Exercise a Maven-installed plugin with an offline release: python3 tests/published_install.py /path/to/komodo"""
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
import sys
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


def install(project, real_home):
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
    os_name = {"Linux": "linux", "Darwin": "macos"}[platform.system()]
    arch = {"arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64"}[platform.machine()]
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


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="published komodo ") as scratch:
        install(Path(scratch) / "consumer", Path(sys.argv[1]).resolve(strict=True))
    print("Published plugin and offline managed installation passed")
