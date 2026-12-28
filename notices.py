"""Stage distribution notices beside the isolated WASI reactor."""

import re
import shutil

ROOT_FILES = ("LICENSE", "LICENSE.wasmify", "DISTRIBUTION.md")
RUBY_TERMS = {"licenses/BSDL": "LICENSE-BSDL", "licenses/COPYING": "LICENSE-RUBY"}


def stage(sdk, out):
    for name in (*ROOT_FILES, *RUBY_TERMS.values()):
        shutil.copyfile(sdk / name, out / name)
    dest = out / "licenses"
    shutil.copytree(sdk / "licenses", dest, ignore=shutil.ignore_patterns("native"))
    manifest = out / "extensions.lock"
    shutil.copyfile(manifest, dest / "extensions.lock")
    gems = {tuple(line.split()[:2]) for line in manifest.read_text().splitlines()}
    for name, version in sorted(gems):
        src = out / ".wasmify/gems" / name
        target = dest / "native" / f"{name}-{version}"
        target.mkdir(parents=True)
        for file in src.iterdir():
            if (
                file.is_file()
                and not file.is_symlink()
                and re.fullmatch(
                    r"(mit-license|license|licence|copying|copyright|notice|legal|bsdl)([._-].*)?",
                    file.name,
                    re.IGNORECASE,
                )
            ):
                shutil.copyfile(file, target / file.name)
        # The released gem omits BSDL. The v3.4.1 tag's BSDL is byte-for-byte
        # identical to the CRuby notice shipped with this SDK.
        if (name, version) == ("date", "3.4.1") and not (target / "BSDL").exists():
            shutil.copyfile(dest / "BSDL", target / "BSDL")
        if not any(target.iterdir()):
            (target / "REVIEW.txt").write_text(
                f"No top-level license found for {name} {version}. Check upstream before redistribution.\n"
            )


def report(root, stream):
    files = [root / name for name in ROOT_FILES]
    # Older isolated builds only have the upstream paths.
    for upstream, alias in RUBY_TERMS.items():
        original = (root / upstream).read_bytes()
        if (root / alias).exists():
            if original != (root / alias).read_bytes():
                raise ValueError(f"license mismatch: {upstream} and {alias}")
            files.append(root / alias)
    files.extend(sorted((root / "licenses").rglob("*")))
    if not (root / "licenses/extensions.lock").is_file():
        files.append(root / "extensions.lock")
    missing = False
    for file in files:
        if file.is_dir():
            continue
        alias = RUBY_TERMS.get(file.relative_to(root).as_posix())
        if alias and (root / alias).exists():
            stream.write(
                f"\n===== {file.relative_to(root)} (see {alias}) =====\n".encode()
            )
            continue
        data = file.read_bytes()
        missing |= file.name == "REVIEW.txt" or (
            not data.strip() and file.name != "extensions.lock"
        )
        stream.write(f"\n===== {file.relative_to(root)} =====\n".encode())
        stream.write(data + b"\n")
    return missing


if __name__ == "__main__":
    import argparse
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Print notices for a trusted SDK or isolated build"
    )
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).parent)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    if report(args.root, sys.stdout.buffer) and args.strict:
        sys.exit("Unresolved notices")
