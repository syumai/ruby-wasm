import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from notices import RUBY_TERMS, report, stage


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

            for original, alias in RUBY_TERMS.items():
                self.assertEqual(
                    (out / original).read_bytes(), (out / alias).read_bytes()
                )
            stream = BytesIO()
            self.assertTrue(report(out, stream))  # b has no upstream license
            for alias in RUBY_TERMS.values():
                self.assertIn(f"===== {alias} =====".encode(), stream.getvalue())

            (out / "LICENSE-BSDL").write_text("mismatched")
            with self.assertRaisesRegex(ValueError, "license mismatch"):
                report(out, BytesIO())

            # Older isolated profiles contain only the upstream filenames.
            for alias in RUBY_TERMS.values():
                (out / alias).unlink()
            legacy = BytesIO()
            self.assertTrue(report(out, legacy))
            self.assertIn((out / "licenses/BSDL").read_bytes(), legacy.getvalue())

    def test_standard_profile(self):
        root = Path(__file__).parent
        for alias in RUBY_TERMS.values():
            self.assertTrue((root / alias).is_file())
        self.assertFalse(report(root, BytesIO()))
