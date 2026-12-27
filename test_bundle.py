import unittest

from bundle import extension_rows


def lock(*extra):
    specs = ("json (2.21.2)", "date (3.5.1)", "bigdecimal (4.1.2)", *extra)
    return (
        "GEM\n  specs:\n"
        + "".join(f"    {s}\n" for s in specs)
        + "\nCHECKSUMS\n"
        + "".join(f"  {s} sha256={'a' * 64}\n" for s in specs)
    )


class LockedExtensions(unittest.TestCase):
    def test_json_builds_both_features(self):
        rows = extension_rows(lock())
        self.assertEqual(
            [row.split()[-1] for row in rows if row.startswith("json 2.21.2 ")],
            ["json/ext/parser", "json/ext/generator"],
        )

    def test_binary_checksum_is_never_used_for_source(self):
        rows = extension_rows(lock("sqlite3 (2.9.6-arm64-darwin)"))
        self.assertNotEqual(rows[0].split()[2], "a" * 64)
        with self.assertRaisesRegex(ValueError, "no pinned source"):
            extension_rows(lock("sqlite3 (2.9.7-arm64-darwin)"))

    def test_invalid_locks(self):
        for text in [
            lock().split("CHECKSUMS")[0],
            lock().replace("2.21.2", "2.21.3", 1),
            lock("date (3.5.2)"),
            lock().replace("sha256=", ""),
        ]:
            with self.assertRaises(ValueError):
                extension_rows(text)
