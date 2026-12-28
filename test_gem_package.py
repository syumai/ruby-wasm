import gzip
import hashlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gem_package as gems


class GemPackage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pkg = self.root / "pkg"
        self.pkg.mkdir()
        self.pkg.joinpath("gruby-extension.json").write_text(
            json.dumps({"ABI": 1, "Mode": "cruby-wasm", "Target": "test"})
        )
        fake = patch.object(gems, "fingerprint", return_value="test")
        fake.start()
        self.addCleanup(fake.stop)

    def test_archive_identity(self):
        file = self.root / "json-2.21.2.gem"
        with tarfile.open(file, "w") as archive:
            data = gzip.compress(
                b"name: json\nversion: !ruby/object:Gem::Version\n  version: 2.21.2\nplatform: ruby\n"
            )
            entry = tarfile.TarInfo("metadata.gz")
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
        rows, source = gems.gem_rows(str(file))
        self.assertEqual(file, source)
        self.assertEqual(len(rows), 2)
        self.assertIn(hashlib.sha256(file.read_bytes()).hexdigest(), rows[0])
        with self.assertRaisesRegex(ValueError, "metadata"):
            gems.gem_rows(str(file.rename(self.root / "json-1.0.0.gem")))

    def test_overrides_and_conflicts(self):
        manifest = self.pkg / "extensions.lock"
        row = f"msgpack 1.8.7 {'a' * 64} ext/msgpack msgpack/msgpack\n"
        manifest.write_text(row)
        roots, rows = gems.selection([self.pkg])
        self.assertEqual(roots["msgpack"], self.pkg)
        self.assertIn("sqlite3", roots)
        self.assertEqual([r for r in rows if r.startswith("msgpack ")], [row])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            gems.selection([self.pkg, self.pkg])
        manifest.write_text(
            f"json 2.21.2 {'a' * 64} ext/json/ext/parser json/ext/parser\n"
        )
        with self.assertRaisesRegex(ValueError, "incomplete"):
            gems.selection([self.pkg])

    def test_unsupported(self):
        for arg in ["unknown@1.0", "msgpack-1.8.7-x86_64-linux.gem", "json@../x"]:
            with self.assertRaises(ValueError):
                gems.gem_rows(arg)
        with (
            patch.object(gems, "fingerprint", return_value="other"),
            self.assertRaisesRegex(ValueError, "different CRuby SDK"),
        ):
            gems.selection([self.pkg])

    def test_offline(self):
        with (
            patch.dict("os.environ", {"GRUBY_OFFLINE": "1"}),
            self.assertRaisesRegex(ValueError, "offline"),
        ):
            gems.gem_rows("json@2.21.2")


if __name__ == "__main__":
    unittest.main()
