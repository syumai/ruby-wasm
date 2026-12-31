"""Build an isolated reactor from source gems pinned by an application lockfile."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import notices
from git_gems import BCRYPT_REMOTE, BCRYPT_REVISION, BCRYPT_SHA

sdk = Path(__file__).resolve().parent
# A platform-specific binary checksum cannot verify a source release.
sources = {
    (
        "sqlite3",
        "2.10.2",
    ): "f1ea68cd3287f8a49f39a088ac9e4bd0ef4e7f394c3d4a60dd4c7e44b0566964",
    (
        "sqlite3",
        "2.9.6",
    ): "956fe606956420d04ac7157d3ace620c8caba2135b2e05c76e483493da24d08e",
}
recipes = {
    "strscan": "strscan strscan",
    "bcrypt": "mri bcrypt_ext",
    "stringio": "stringio stringio",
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


def registry_digest(name, version):
    url = f"https://rubygems.org/api/v2/rubygems/{name}/versions/{version}.json?platform=ruby"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.load(response)
    if (data["name"], data["version"], data["platform"]) != (name, version, "ruby"):
        raise ValueError(f"unexpected source metadata for {name} {version}")
    return data["sha"]


def read_pins(path):
    pins = {}
    for row in path.read_text().splitlines():
        name, version, digest, _, _ = row.split()
        if pins.setdefault((name, version), digest) != digest:
            raise ValueError(f"conflicting source pins for {name}")
    return pins


def extension_rows(text, pins=None, resolve=None):
    text = text.replace("\r\n", "\n")
    body, separator, checksums = text.partition("\nCHECKSUMS\n")
    specs = {}
    git = {}
    for block in re.split(r"\n\s*\n", body):
        if block.split("\n")[0] not in ("GEM", "GIT", "PATH", "PLUGIN"):
            continue
        remotes = re.findall(r"^  remote: (.+)$", block, re.MULTILINE)
        for name, spec in re.findall(
            r"^    ([\w.-]+) \(([^)]+)\)$", block, re.MULTILINE
        ):
            if (
                name
                in (
                    "io-console",
                    "nio4r",
                    "nokogiri",
                    "psych",
                    "pg",
                    "mysql2",
                    "ffi",
                    "oj",
                    "rugged",
                    "grpc",
                    "google-protobuf",
                    "zlib",
                    "openssl",
                    "sassc",
                    "unf_ext",
                    "yajl-ruby",
                    "eventmachine",
                    "redcarpet",
                    "ox",
                    "commonmarker",
                )
                and name not in specs
            ):
                print(f"No locked WASI native recipe for {name}", file=sys.stderr)
            if (
                name == "bcrypt"
                and spec == "3.1.22"
                and block.startswith("GIT\n")
                and remotes == [BCRYPT_REMOTE]
                and re.findall(r"^  revision: (.+)$", block, re.MULTILINE)
                == [BCRYPT_REVISION]
            ):
                if name in specs:
                    raise ValueError("conflicting bcrypt dependencies")
                git[name] = BCRYPT_SHA
            elif name in git or (
                name in recipes
                and (
                    not block.startswith("GEM\n")
                    or remotes
                    not in (["https://rubygems.org/"], ["https://rubygems.org"])
                )
            ):
                raise ValueError(
                    f"cannot substitute RubyGems source for {name} from another registry, git or path"
                )
            specs.setdefault(name, set()).add(spec)
    if not specs:
        raise ValueError("no Bundler specs found")
    if recipes.keys() & specs.keys() and not separator and pins is None and not resolve:
        raise ValueError(
            "Gemfile.lock lacks CHECKSUMS. Generate source pins with --plan --resolve"
        )
    rows = []
    for name, recipe in recipes.items():
        if name not in specs:
            continue
        versions = set()
        for spec in specs[name]:
            match = re.fullmatch(r"(\d+(?:\.\d+)*)(?:-[\w.-]+)?", spec)
            if not match:
                raise ValueError(f"unsupported {name} version: {spec}")
            versions.add(match[1])
        if len(versions) != 1:
            raise ValueError(f"expected one locked {name} version")
        version = versions.pop()
        hashes = {}
        if separator and name not in git:
            for spec, digest in re.findall(
                rf"^  {re.escape(name)} \(([^)]+)\) sha256=([0-9a-f]{{64}})$",
                checksums,
                re.MULTILINE,
            ):
                if spec in hashes:
                    raise ValueError(f"duplicate checksum for {name} {spec}")
                hashes[spec] = digest
            if set(hashes) != specs[name]:
                raise ValueError(f"missing or inconsistent checksums for {name}")
        key = (name, version)
        digest = git.get(name) or hashes.get(version) or sources.get(key)
        pin = None if name in git else (pins or {}).get(key)
        if digest and pin and pin != digest:
            raise ValueError(f"source pin conflicts with checksum for {name}")
        digest = digest or pin
        if not digest and resolve:
            digest = resolve(name, version)
        if not digest or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError(f"no pinned source gem for {name} {version}")
        fields = iter(recipe.split())
        for ext, feature in zip(fields, fields):
            rows.append(f"{name} {version} {digest} ext/{ext} {feature}\n")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("lock", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--resolve", action="store_true")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--pins", type=Path)
    parser.add_argument("--wasm-only", action="store_true")
    args = parser.parse_args()
    lock = args.lock.resolve()
    dest = args.dest.resolve()
    original = lock.read_bytes()
    if args.plan and args.wasm_only:
        parser.error("--plan and --wasm-only cannot be combined")
    if args.resolve and not args.plan:
        parser.error("--resolve requires --plan")
    pins = read_pins(args.pins) if args.pins else None
    rows = extension_rows(
        original.decode(), pins, registry_digest if args.resolve else None
    )
    if args.plan:
        dest.mkdir(exist_ok=True, parents=True)
        (dest / "extensions.lock").write_text("".join(rows))
        print(f"Wrote {len(rows)} features to {dest / 'extensions.lock'}")
        return
    out = build(rows, dest, args.wasm_only)
    if lock.read_bytes() != original:
        raise ValueError("Gemfile.lock changed during build")
    (out / "lock.sha256").write_text(hashlib.sha256(original).hexdigest() + "\n")
    link = dest / (out.name + ".tmp")
    link.symlink_to(out.name)
    link.replace(dest / "current")


def prepare(rows, dest):
    selected = {line.split()[0] for line in rows}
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
        "wasmify.json",
        "wasi_mkstemp.h",
    ]:
        (out / name).symlink_to(sdk / name)
    for name in [
        "git_gems.py",
        "build_gems.py",
        "wasi_sqlite.c",
        "link_reactor.sh",
        "stdlib.py",
        "tune_codegen.py",
        "generate.sh",
    ]:
        shutil.copy2(sdk / name, out / name)
    shutil.copytree(sdk / "proto", out / "proto")
    overridden = {
        "date": "date_",
        "bigdecimal": "decimal_",
        "strscan": "strscan.o",
        "stringio": "stringio.o",
    }
    skip = tuple(prefix for name, prefix in overridden.items() if name in selected)
    for obj in (sdk / ".wasmify/ext").glob("*.o"):
        if not obj.name.startswith(skip):
            shutil.copyfile(obj, work / "ext" / obj.name)
    shutil.copyfile(sdk / ".wasmify/reactor.o", work / "reactor.o")
    shutil.copyfile(sdk / ".wasmify/wasi_dup.o", work / "wasi_dup.o")
    (out / "extensions.lock").write_text("".join(rows))
    (out / "lock-profile").touch()
    return out


def build(rows, dest, wasm_only=False, install=None):
    out = prepare(rows, dest)
    selected = {line.split()[0] for line in rows}
    work = out / ".wasmify"
    env = os.environ.copy()

    def run(*args):
        subprocess.run(args, cwd=out, env=env, check=True)

    if install:
        install(out)
    else:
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
    json_objects = []
    if "json" not in selected:
        json_objects = [sdk / ".wasmify" / obj for obj in ("parser.o", "generator.o")]
    run("bash", "link_reactor.sh", *json_objects)
    run(sys.executable, sdk / "pack_bundle.py", sdk)
    notices.stage(sdk, out)
    if not wasm_only:
        run("bash", "generate.sh")
    return out


if __name__ == "__main__":
    main()
