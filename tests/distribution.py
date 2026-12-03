"""Regression tests for private distribution installation. Uses only synthetic releases."""
import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ACCESS = Path(__file__).resolve().parents[1] / "src/main/resources/dev/elide/komodo/access"
sys.path.insert(0, str(ACCESS))
import provision


class InstallationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.archive = self.work / "release.tar.gz"
        self.root = "komodo-1.0-linux-amd64"

    def bundle(self, extra=None):
        with tarfile.open(self.archive, "w:gz") as tar:
            for name in ("komodo", "komodoc", "lib/stdlib.jar"):
                info = tarfile.TarInfo(self.root + "/" + name)
                info.size = 1
                info.mode = 0o755 if name.startswith("komodo") else 0o644
                tar.addfile(info, io.BytesIO(b"x"))
            if extra:
                tar.addfile(extra)
        return hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def run_install(self, pin, *args):
        return subprocess.run([sys.executable, "-B", ACCESS / "provision.py", "install", "--platform", "linux_x86_64",
                               "--version", "1.0", "--cache", self.work / "cache", "--sha256", pin, *args],
                              text=True, capture_output=True)

    def test_concurrent_install_offline_and_checksum(self):
        pin = self.bundle()
        cold = self.run_install(pin, "--offline")
        self.assertNotEqual(cold.returncode, 0)
        self.assertIn("absent from the local cache", cold.stderr)
        wrong = "a" * 64
        bad = self.run_install(wrong, "--archive", self.archive)
        self.assertIn("SHA-256 mismatch", bad.stderr)
        self.assertFalse((self.work / "cache" / wrong / self.root).exists())
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            attempts = [pool.submit(self.run_install, pin, "--offline", "--archive", self.archive) for _ in range(2)]
            for attempt in attempts:
                result = attempt.result()
                self.assertEqual(result.returncode, 0, result.stderr)
        home = self.work / "cache" / pin / self.root
        self.assertTrue(os.access(home / "komodo", os.X_OK))
        self.assertEqual((home / "lib/stdlib.jar").read_bytes(), b"x")
        self.archive.unlink()
        self.assertEqual(self.run_install(pin, "--offline").returncode, 0)

    def test_unsafe_entries_never_install(self):
        link = tarfile.TarInfo(self.root + "/link")
        link.type, link.linkname = tarfile.SYMTYPE, "/tmp"
        for extra in (tarfile.TarInfo(self.root + "/../../escape"), link):
            pin = self.bundle(extra)
            self.assertNotEqual(self.run_install(pin, "--archive", self.archive).returncode, 0)
            self.assertFalse((self.work / "cache" / pin / self.root).exists())

    def test_ticket_used_only_as_download_header(self):
        helper = self.work / "helper"
        helper.write_text("#!/bin/sh\ncat > \"$INPUT_LOG\"\nprintf '%s' "
                          "'{\"headers\":{\"Authorization\":[\"Bearer fixture-ticket\"]}}'\n")
        helper.chmod(0o700)
        uri = "https://api.elide.cloud/v1/bundles/files/komodo/1.0/linux_x86_64"
        inputs = self.work / "stdin"
        with mock.patch.dict(os.environ, KOMODO_CREDENTIAL_HELPER=str(helper), INPUT_LOG=str(inputs)), \
             mock.patch.object(provision, "build_opener") as opener:
            with self.assertRaises(provision.ProvisionError):
                provision.download("https://other.example/foreign", self.archive)
            self.assertFalse(inputs.exists())
            opener.assert_not_called()
            opener.return_value.open.return_value = io.BytesIO(b"bundle")
            provision.download(uri, self.archive)
            self.assertIsInstance(opener.call_args.args[0], provision.cloud_access.NoRedirect)
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, uri)
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-ticket")
        self.assertEqual(json.loads(inputs.read_text()), {"uri": uri})
        self.assertEqual(self.archive.read_bytes(), b"bundle")


if __name__ == "__main__":
    unittest.main()
