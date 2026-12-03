"""Install a verified release in a private user cache; invoked only by the access tasks."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

import cloud_access


PLATFORMS = {"linux_x86_64": "linux-amd64", "linux_aarch64": "linux-arm64",
             "macos_x86_64": "macos-amd64", "macos_aarch64": "macos-arm64"}


class ProvisionError(Exception):
    """An actionable, credential-free diagnostic."""


def download(uri, target):
    if not cloud_access.allowed_uri(uri):
        raise ProvisionError("Unrecognized Komodo artifact endpoint.")
    helper = os.environ.get("KOMODO_CREDENTIAL_HELPER")
    if helper:
        # The Bazel helper protocol keeps the ticket out of argv, Gradle properties and logs.
        result = subprocess.run([helper, "get"], input=json.dumps({"uri": uri}), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        if result.returncode:
            raise ProvisionError("The Komodo credential helper could not authorize this download.")
        credentials = json.loads(result.stdout)
    else:
        signal.signal(signal.SIGALRM, cloud_access.timed_out)
        signal.alarm(45)
        try:
            credentials = cloud_access.get(uri)
        finally:
            signal.alarm(0)
    headers = credentials.get("headers") if isinstance(credentials, dict) else None
    values = headers.get("Authorization") if isinstance(headers, dict) else None
    if not isinstance(values, list) or len(values) != 1 or not re.fullmatch(r"Bearer [!-~]+", values[0]):
        raise ProvisionError("A bearer download ticket is required. Run komodoLogin or configure the CI helper.")
    request = Request(uri, headers={"Authorization": values[0]})
    with build_opener(cloud_access.NoRedirect()).open(request, timeout=60) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out)


def unpack(archive, stage, root):
    # Only release directories and regular files are accepted. No link may escape the staging area.
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != root:
                raise ProvisionError("Unexpected path in Komodo archive.")
            dest = stage / path
            if member.isdir():
                dest.mkdir(parents=True, exist_ok=True)
            elif member.isreg():
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
                dest.chmod(0o700 if member.mode & 0o111 else 0o600)
            else:
                raise ProvisionError("Unsupported entry type in Komodo archive.")
    home = stage / root
    if not all((home / name).is_file() and os.access(home / name, os.X_OK) for name in ("komodo", "komodoc")):
        raise ProvisionError("Expected komodo and komodoc executables in the release directory.")
    return home


def install(args):
    if not re.fullmatch(r"[0-9][0-9A-Za-z.-]*", args.version):
        raise ProvisionError("Invalid Komodo release version.")
    if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
        raise ProvisionError("Supply the distributor's 64-character lowercase SHA-256 pin for this platform.")
    root = "komodo-" + args.version + "-" + PLATFORMS[args.platform]
    cache = args.cache / args.sha256
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (cache / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (cache / root).is_dir():
            return
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            stage = Path(directory)
            archive = stage / "download.tar.gz"
            if args.archive:
                # Verify and extract the same private copy even if the original file changes.
                shutil.copyfile(args.archive, archive)
            elif args.offline:
                raise ProvisionError("Komodo is absent from the local cache. Supply a local archive or run online.")
            else:
                uri = f"{cloud_access.API}/v1/bundles/files/komodo/{args.version}/{args.platform}"
                download(uri, archive)
            digest = hashlib.sha256()
            with archive.open("rb") as src:
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest() != args.sha256:
                raise ProvisionError("Komodo archive SHA-256 mismatch.")
            unpack(archive, stage, root).rename(cache / root)


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("login")
    install_parser = actions.add_parser("install")
    for key in ("version", "sha256", "cache", "platform"):
        install_parser.add_argument("--" + key, required=True, type=Path if key == "cache" else str)
    install_parser.add_argument("--archive", type=Path)
    install_parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.action == "login":
        cloud_access.login()
    else:
        install(args)


if __name__ == "__main__":
    try:
        main()
    except HTTPError as err:
        hints = {401: "Run komodoLogin.", 403: "Check your workspace license.", 404: "Check release and platform.",
                 412: "Connect your GitHub account in Cloud Integrations."}
        sys.exit(f"Cloud returned HTTP {err.code}. " + hints.get(err.code, "Check the download service."))
    except ProvisionError as err:
        sys.exit(str(err))
    except (URLError, OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, EOFError, tarfile.TarError):
        sys.exit("Komodo provisioning failed. Check local inputs and the Cloud session (komodoLogin).")
