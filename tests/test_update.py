import base64
import hashlib
import io
import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from claude_live import __version__, update
from empaquetar.firmar import sign

ROOT = Path(__file__).parent.parent


class Update(unittest.TestCase):
    def setUp(self):
        self.private = Ed25519PrivateKey.generate()
        self.key = base64.b64encode(self.private.public_key().public_bytes_raw()).decode()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = b"instalador" * 100000
        path = Path(self.tmp.name) / "original.exe"
        path.write_bytes(self.data)
        self.manifest = sign(path, "99.0.0", self.private)
        self.cache = os.path.join(self.tmp.name, "cache")

    def test_version_matches_project(self):
        self.assertEqual(tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"], __version__)

    def test_signature(self):
        info = update.verify(self.manifest, self.key)
        self.assertEqual((info["version"], info["size"], info["sha256"]),
                         ("99.0.0", len(self.data), hashlib.sha256(self.data).hexdigest()))
        with self.assertRaises(ValueError):  # firmado con otra clave
            update.verify(self.manifest)
        changed = json.loads(self.manifest)
        changed["payload"] = changed["payload"].replace("99.0.0", "99.0.1")
        for bad in (json.dumps(changed), "", "[]", "{}", "<html>", '{"payload": 1, "signature": "a"}'):
            with self.assertRaises(ValueError, msg=bad):
                update.verify(bad, self.key)

    def test_signed_but_dangerous(self):
        for version in ("../../x", "1.2", "1.2.3/..", "1.2.3\n"):
            payload = json.dumps({"version": version, "size": 1, "sha256": "0" * 64})
            raw = json.dumps({"payload": payload, "signature": base64.b64encode(self.private.sign(payload.encode())).decode()})
            with self.assertRaises(ValueError, msg=version):
                update.verify(raw, self.key)

    def test_only_newer(self):
        for latest, current, expected in (("0.10.0", "0.9.9", True), ("0.1.5", "0.1.5", False), ("0.1.4", "0.1.5", False)):
            with patch.object(update, "verify", return_value={"version": latest}), patch.object(update, "__version__", current), \
                    patch.object(update.urllib.request, "urlopen", return_value=io.BytesIO(b"")):
                self.assertEqual(bool(update.check()), expected, (latest, current))

    def fetch(self, body):
        info, seen = update.verify(self.manifest, self.key), []
        with patch.object(update, "CACHE", self.cache), patch.object(update.urllib.request, "urlopen", return_value=io.BytesIO(body)) as get:
            try:
                return update.download(info, seen.append), seen
            finally:
                self.assertEqual(get.call_args.args[0], update.REPO + "download/v99.0.0/orbwisp-99.0.0-windows.exe")

    def test_download(self):
        path, seen = self.fetch(self.data)
        self.assertEqual(Path(path).read_bytes(), self.data)
        self.assertEqual(seen[-1], 100)
        with patch.object(update, "CACHE", self.cache):
            update.clean()
        self.assertEqual(os.listdir(self.cache), [])

    def test_damaged_download_is_deleted(self):
        for body in (self.data[:-1], self.data + b"x", b"y" + self.data[1:]):
            with self.assertRaises(OSError):
                self.fetch(body)
            self.assertEqual(os.listdir(self.cache), [])

    def test_only_installed_windows(self):
        self.assertFalse(update.supported())


if __name__ == "__main__":
    unittest.main()
