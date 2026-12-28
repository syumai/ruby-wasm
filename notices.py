"""Stage distribution notices beside the isolated WASI reactor."""

import re
import shutil


def stage(sdk, out):
    for name in ("LICENSE", "LICENSE.wasmify", "DISTRIBUTION.md"):
        shutil.copyfile(sdk / name, out / name)
    dest = out / "licenses"
    shutil.copytree(sdk / "licenses", dest)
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
                    r"(license|licence|copying|copyright|notice|legal|bsdl)([._-].*)?",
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
