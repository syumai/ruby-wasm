import tempfile
import unittest
from pathlib import Path

from notices import stage


class Distribution(unittest.TestCase):
    def test_locked_notices(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "extensions.lock").write_text(
                "a 1 hash ext/parser parser\na 1 hash ext/generator generator\nb 2 hash ext/b b\n"
            )
            root = out / ".wasmify/gems"
            (root / "a").mkdir(parents=True)
            (root / "b").mkdir()
            for name in ["LICENSE.txt", "NOTICE", "BSDL", "COPYING", "code.rb"]:
                (root / "a" / name).write_text(name)
            stage(Path(__file__).parent, out)
            native = out / "licenses/native"
            self.assertEqual(
                sorted(p.name for p in (native / "a-1").iterdir()),
                ["BSDL", "COPYING", "LICENSE.txt", "NOTICE"],
            )
            self.assertTrue((native / "b-2/REVIEW.txt").exists())
            self.assertTrue((out / "licenses/LEGAL").exists())
