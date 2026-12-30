import unittest

from bundle import extension_rows


def lock(*extra):
    specs = ("json (2.21.2)", "date (3.5.1)", "bigdecimal (4.1.2)", *extra)
    return (
        "GEM\n  remote: https://rubygems.org/\n  specs:\n"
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

    def test_sparse_project(self):
        body = "GEM\n  remote: https://rubygems.org/\n  specs:\n    rack (3.2.7)\n"
        self.assertEqual(extension_rows(body), [])
        self.assertEqual(
            extension_rows(
                body + "    strscan (3.2.1)\n", pins={("strscan", "3.2.1"): "a" * 64}
            )[0].split()[-1],
            "strscan",
        )

    def test_no_checksums_can_use_reviewed_pins(self):
        old = lock("stringio (3.2.0)").split("CHECKSUMS")[0]
        rows = extension_rows(old, resolve=lambda *_: "a" * 64)
        pins = {(row.split()[0], row.split()[1]): row.split()[2] for row in rows}
        self.assertEqual(extension_rows(old.replace("\n", "\r\n"), pins=pins), rows)
        with self.assertRaisesRegex(ValueError, "no pinned source"):
            extension_rows(old.replace("3.2.0", "3.2.1"), pins=pins)

    def test_resolver_does_not_override_checksums(self):
        with self.assertRaisesRegex(ValueError, "conflicts"):
            extension_rows(lock(), pins={("json", "2.21.2"): "b" * 64})
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            extension_rows(
                lock().replace("sha256=", "bad="), resolve=lambda *_: "a" * 64
            )
        self.assertEqual(
            extension_rows(lock(), resolve=lambda *_: self.fail()),
            extension_rows(lock()),
        )

    def test_refuse_substitution_of_private_or_git_source(self):
        for bad in [
            lock().replace("GEM", "PATH"),
            lock().replace("GEM", "GIT"),
            lock().replace("rubygems.org", "example.org"),
        ]:
            with self.assertRaisesRegex(ValueError, "cannot substitute"):
                extension_rows(bad, resolve=lambda *_: self.fail())

    def test_platform_specific_releases(self):
        app = lock("sqlite3 (2.11.0-arm64-darwin)", "sqlite3 (2.11.0-x86_64-linux-gnu)")
        rows = extension_rows(app, resolve=lambda *_: "b" * 64)
        self.assertEqual(rows[0].split()[2], "b" * 64)

    def test_bcrypt_git_revision_is_exact(self):
        from git_gems import BCRYPT_REMOTE, BCRYPT_REVISION, BCRYPT_SHA

        source = f"GIT\n  remote: {BCRYPT_REMOTE}\n  revision: {BCRYPT_REVISION}\n  specs:\n    bcrypt (3.1.22)\n\n"
        rows = extension_rows(source + lock(), pins={("bcrypt", "3.1.22"): "a" * 64})
        self.assertEqual(
            rows[0].split(), ["bcrypt", "3.1.22", BCRYPT_SHA, "ext/mri", "bcrypt_ext"]
        )
        for bad in [
            source.replace(BCRYPT_REVISION, "0" * 40),
            source.replace("3.1.22", "3.1.20"),
        ]:
            with self.assertRaises(ValueError):
                extension_rows(bad + lock())


class CooperativeJobs(unittest.TestCase):
    def test_archive_contains_current_adapters(self):
        from pathlib import Path
        from zipfile import ZipFile

        root = Path(__file__).parent
        with ZipFile(root / "ruby-stdlib.zip") as archive:
            for name in ("jobs", "active_job"):
                self.assertEqual(
                    archive.read(f"wasi/{name}.rb"),
                    (root / f"wasi_{name}.rb").read_bytes(),
                )
