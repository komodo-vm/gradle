"""Verify immutable version artifacts for both Gradle publications against the staged bytes."""
import hashlib
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import urlopen

mode, version = sys.argv[1:]
root = Path("build/staging-repository")
implementation = Path("dev/elide/komodo/gradle-komodo") / version / f"gradle-komodo-{version}"
marker = "dev.elide.komodo.jvm.gradle.plugin"
paths = [Path(f"{implementation}.{ext}") for ext in ("jar", "pom", "module")]
paths.append(Path("dev/elide/komodo/jvm") / marker / version / f"{marker}-{version}.pom")
for attempt in range(6 if mode == "verify" else 1):
    missing = []
    for path in paths:
        expected = hashlib.sha256((root / path).read_bytes()).digest()
        try:
            with urlopen("https://maven.elide.dev/" + path.as_posix(), timeout=30) as response:
                actual = hashlib.sha256(response.read()).digest()
        except HTTPError as err:
            if err.code != 404:
                raise
            missing.append(str(path))
            continue
        if actual != expected:
            sys.exit(f"Release artifact differs from staged bytes: {path}")
    if mode == "preflight":
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print(f"complete={str(not missing).lower()}", file=out)
        break
    if not missing:
        break
    if attempt == 5:
        sys.exit("Missing release artifacts: " + ", ".join(missing))
    time.sleep(10)
