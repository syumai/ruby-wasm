"""Build an isolated reactor from source gems pinned by a checksummed lockfile."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sdk = Path(__file__).resolve().parent
# A platform-specific binary checksum cannot verify a source release.
sources = {
    (
        "sqlite3",
        "2.9.6",
    ): "956fe606956420d04ac7157d3ace620c8caba2135b2e05c76e483493da24d08e"
}
recipes = {
    "sqlite3": "sqlite3 sqlite3/sqlite3_native",
    "json": "json/ext/parser json/ext/parser json/ext/generator json/ext/generator",
    "bigdecimal": "bigdecimal bigdecimal",
    "date": "date date_core",
    "msgpack": "msgpack msgpack/msgpack",
    "erb": "erb/escape erb/escape",
    "prism": "prism prism/prism",
    "websocket-driver": "websocket-driver websocket_mask",
    "racc": "racc/cparse racc/cparse",
    "bootsnap": "bootsnap bootsnap/bootsnap",
    "debug": "debug debug/debug",
    "puma": "puma_http11 puma/puma_http11",
    "rbs": "rbs_extension rbs_extension",
}


def extension_rows(text):
    _, separator, checksums = text.partition("\nCHECKSUMS\n")
    if not separator:
        raise ValueError("expected Gemfile.lock with CHECKSUMS")
    for name in ("io-console", "nio4r", "nokogiri"):
        if re.search(rf"^    {name} \(", text, re.MULTILINE):
            print(f"No WASI native recipe for {name}", file=sys.stderr)
    rows = []
    for name, recipe in recipes.items():
        specs = re.findall(rf"^    {re.escape(name)} \(([^)]+)\)$", text, re.MULTILINE)
        if not specs and name not in ("json", "date", "bigdecimal"):
            continue
        matches = re.findall(
            rf"^  {re.escape(name)} \(([0-9.]+)(-[\w-]+)?\) sha256=([0-9a-f]{{64}})$",
            checksums,
            re.MULTILINE,
        )
        if not specs or set(specs) != {v + platform for v, platform, _ in matches}:
            raise ValueError(f"missing or inconsistent checksums for {name}")
        versions = {v for v, _, _ in matches}
        if len(versions) != 1:
            raise ValueError(f"expected one checksummed {name} version")
        version = versions.pop()
        digest = next(
            (h for _, platform, h in matches if not platform),
            sources.get((name, version)),
        )
        if not digest:
            raise ValueError(f"no pinned source gem for {name} {version}")
        fields = iter(recipe.split())
        for ext, feature in zip(fields, fields):
            rows.append(f"{name} {version} {digest} ext/{ext} {feature}\n")
    return rows


def main():
    lock = Path(sys.argv[1]).resolve()
    dest = Path(sys.argv[2]).resolve()
    original = lock.read_bytes()
    rows = extension_rows(original.decode())
    if not (sdk / ".wasmify/reactor.o").exists():
        raise SystemExit("Prepare the CRuby SDK with make wasm first")
    dest.mkdir(exist_ok=True, parents=True)
    out = Path(tempfile.mkdtemp(dir=dest, prefix="build-"))
    print(f"Building in {out}", flush=True)
    work = out / ".wasmify"
    (work / "ext").mkdir(parents=True)
    for name in ["wasi-sdk", "binaryen-version_130", "buf", "protoc-gen-wasmify-go"]:
        (work / name).symlink_to(sdk / ".wasmify" / name)
    for name in [
        "ruby-src",
        "bridge",
        "binding.cc",
        "binding.h",
        "buf.yaml",
        "buf.gen.yaml",
        "image.go.in",
        "wasmify.json",
        "wasi_mkstemp.h",
    ]:
        (out / name).symlink_to(sdk / name)
    for name in [
        "build_gems.py",
        "link_reactor.sh",
        "stdlib.py",
        "pack.py",
        "generate.sh",
    ]:
        shutil.copy2(sdk / name, out / name)
    shutil.copytree(sdk / "proto", out / "proto")
    for obj in (sdk / ".wasmify/ext").glob("*.o"):
        if not obj.name.startswith(("date_", "decimal_")):
            shutil.copyfile(obj, work / "ext" / obj.name)
    shutil.copyfile(sdk / ".wasmify/reactor.o", work / "reactor.o")
    (out / "extensions.lock").write_text("".join(rows))
    env = os.environ.copy()

    def run(*args):
        subprocess.run(args, cwd=out, env=env, check=True)

    run(sys.executable, "build_gems.py")
    with (work / "stdlib.c").open("wb") as f:
        subprocess.run([sys.executable, "stdlib.py"], cwd=out, stdout=f, check=True)
    run(
        work / "wasi-sdk/bin/clang",
        "-O2",
        "-Iruby-src/include",
        "-Iruby-src/.ext/include/wasm32-wasi",
        "-Iruby-src",
        "-D_WASI_EMULATED_SIGNAL",
        "-D_WASI_EMULATED_MMAN",
        "-D_WASI_EMULATED_GETPID",
        "-D_WASI_EMULATED_PROCESS_CLOCKS",
        "-c",
        ".wasmify/stdlib.c",
        "-o",
        ".wasmify/stdlib.o",
    )
    run("bash", "link_reactor.sh")
    run(sys.executable, sdk / "pack_bundle.py", sdk)
    run("bash", "generate.sh")
    if lock.read_bytes() != original:
        raise ValueError("Gemfile.lock changed during build")
    (out / "lock.sha256").write_text(hashlib.sha256(original).hexdigest() + "\n")
    link = dest / (out.name + ".tmp")
    link.symlink_to(out.name)
    link.replace(dest / "current")


if __name__ == "__main__":
    main()
