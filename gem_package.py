"""Build reusable CRuby WASI archives, then link them into a single reactor."""

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import bundle
import notices

sdk = bundle.sdk


def registry_digest(name, version):
    if os.environ.get("GRUBY_OFFLINE") == "1":
        raise ValueError(
            f"offline: supply a source .gem or a digest for {name} {version}"
        )
    return bundle.registry_digest(name, version)


def gem_rows(spec):
    file = Path(spec)
    if spec.endswith(".gem"):
        m = re.fullmatch(r"([\w-]+)-(\d+(?:\.\d+)*)\.gem", file.name)
        if not m:
            raise ValueError(f"expected a source name-version.gem: {file}")
        name, version = m.groups()
        with tarfile.open(file) as gem:
            metadata = gzip.decompress(gem.extractfile("metadata.gz").read()).decode()
            if not (
                re.search(rf"^name: {re.escape(name)}$", metadata, re.MULTILINE)
                and re.search(
                    rf"^version: !ruby/object:Gem::Version\n  version: ['\"]?{re.escape(version)}['\"]?$",
                    metadata,
                    re.MULTILINE,
                )
                and re.search(r"^platform: ruby$", metadata, re.MULTILINE)
            ):
                raise ValueError(f"source metadata does not match {file}")
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    else:
        name, _, version = spec.partition("@")
        file = None
        digest = None
    if name not in bundle.recipes:
        raise ValueError(f"no WASI recipe for {name}")
    if digest is None:
        for line in (sdk / "extensions.lock").read_text().splitlines():
            n, v, sha, *_ = line.split()
            if n == name and (not version or v == version):
                version, digest = v, sha
                break
        if not digest:
            if not re.fullmatch(r"\d+(?:\.\d+)*", version):
                raise ValueError(f"use {name}@VERSION or a local source .gem")
            digest = registry_digest(name, version)
    fields = iter(bundle.recipes[name].split())
    return [
        f"{name} {version} {digest} ext/{ext} {feature}\n"
        for ext, feature in zip(fields, fields)
    ], file


def fingerprint():
    return hashlib.sha256((sdk / "ruby-src/libruby-static.a").read_bytes()).hexdigest()


def package(dest, specs, lock=None, pins=None, resolve=False):
    files = []
    rows = []
    if lock:
        if specs:
            raise ValueError("choose source gems or -lock")
        rows = bundle.extension_rows(
            lock.read_text(),
            bundle.read_pins(pins) if pins else None,
            registry_digest if resolve else None,
        )
    else:
        seen = set()
        for spec in specs:
            entries, file = gem_rows(spec)
            name = entries[0].split()[0]
            if name in seen:
                raise ValueError(f"duplicate gem {name}")
            seen.add(name)
            rows.extend(entries)
            if file:
                files.append(file)
    if not rows:
        raise ValueError("no supported extensions selected")
    with tempfile.TemporaryDirectory() as tmp:
        out = bundle.prepare(rows, Path(tmp))
        work = out / ".wasmify"
        gems = work / "gems"
        gems.mkdir()
        for file in files:
            shutil.copyfile(file, gems / file.name)
        for row in rows:
            name, version, digest, *_ = row.split()
            file = f"{name}-{version}.gem"
            if name == "bcrypt" and digest == bundle.BCRYPT_SHA:
                file = f"bcrypt-{bundle.BCRYPT_REVISION}.tar.gz"
            for cache in (
                sdk / ".wasmify/gems",
                Path(os.environ.get("GRUBY_GEM_CACHE", tmp)),
            ):
                if (gems / file).exists():
                    break
                if (cache / file).is_file():
                    shutil.copyfile(cache / file, gems / file)
                    break
            if os.environ.get("GRUBY_OFFLINE") == "1" and not (gems / file).is_file():
                raise ValueError(f"offline: {file} missing from cache")
        subprocess.run([sys.executable, "build_gems.py"], cwd=out, check=True)
        notices.stage(sdk, out)
        for name in {row.split()[0] for row in rows}:
            lib = gems / name / "lib"
            if lib.exists():
                shutil.copytree(lib, dest / "gems" / name / "lib")
            if name == "rbs":
                for resource in ("core", "stdlib", "schema"):
                    if (gems / name / resource).is_dir():
                        shutil.copytree(
                            gems / name / resource, dest / "gems" / name / resource
                        )
        for line in (work / "gem-libs").read_text().splitlines():
            path = Path(line.strip('"')).relative_to(".wasmify")
            (dest / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(work / path, dest / path)
        shutil.copyfile(out / "extensions.lock", dest / "extensions.lock")
        shutil.copytree(out / "licenses/native", dest / "licenses")
        (dest / "gruby-extension.json").write_text(
            json.dumps({"ABI": 1, "Mode": "cruby-wasm", "Target": fingerprint()})
        )


def selection(packages):
    roots = {}
    rows = []
    target = fingerprint()
    for pkg in packages:
        info = json.loads((pkg / "gruby-extension.json").read_text())
        if info != {"ABI": 1, "Mode": "cruby-wasm", "Target": target}:
            raise ValueError(f"{pkg} requires a different CRuby SDK")
        manifest = (pkg / "extensions.lock").read_text().splitlines()
        if not manifest:
            raise ValueError(f"empty package {pkg}")
        while manifest:
            name, version, digest, _, _ = manifest[0].split()
            if name in roots:
                raise ValueError(f"duplicate gem {name}")
            if (
                name not in bundle.recipes
                or not re.fullmatch(r"\d+(?:\.\d+)*", version)
                or not re.fullmatch("[0-9a-f]{64}", digest)
            ):
                raise ValueError(f"invalid gem row: {manifest[0]}")
            fields = iter(bundle.recipes[name].split())
            expected = [
                f"{name} {version} {digest} ext/{ext} {feature}"
                for ext, feature in zip(fields, fields)
            ]
            if manifest[: len(expected)] != expected:
                raise ValueError(f"incomplete or invalid recipe for {name}")
            roots[name] = pkg
            rows.extend(row + "\n" for row in expected)
            del manifest[: len(expected)]
    selected = set(roots)
    for row in (sdk / "extensions.lock").read_text().splitlines():
        name = row.split()[0]
        if name not in selected:
            roots[name] = sdk / ".wasmify"
            rows.append(row + "\n")
    return roots, rows


def cache_key(roots, rows):
    # Include the prepared base reactor, generator, recipes, archives, Ruby
    # files and notices. Different builds of the same gem may have different C flags.
    h = hashlib.sha256("".join(rows).encode())

    def add(path, key):
        with path.open("rb") as f:
            h.update(key.encode() + b"\0" + hashlib.file_digest(f, "sha256").digest())

    for path in [
        "ruby.wasm",
        "ruby-stdlib.zip",
        "bundle.py",
        "gem_package.py",
        "pack_bundle.py",
        "stdlib.py",
        "notices.py",
        "link_reactor.sh",
        "generate.sh",
        "tune_codegen.py",
        "buf.gen.yaml",
        "proto/ruby.proto",
        "binding.cc",
        "binding.h",
        ".wasmify/reactor.o",
        ".wasmify/wasi_dup.o",
        ".wasmify/protoc-gen-wasmify-go",
    ]:
        add(sdk / path, path)
    for obj in sorted((sdk / ".wasmify/ext").glob("*.o")):
        add(obj, obj.name)
    for line in rows:
        name, _, _, ext, feature = line.split()
        if roots[name] == sdk / ".wasmify":
            archive = Path("gems", name, ext, Path(feature).name + ".a")
            add(roots[name] / archive, str(archive))
            if name == "sqlite3":
                add(roots[name] / "sql/libsqlite3.a", "libsqlite3.a")
    for root in dict.fromkeys(roots.values()):
        if root == sdk / ".wasmify":
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and "_linked" not in path.relative_to(root).parts:
                add(path, str(path.relative_to(root)))
    return h.hexdigest()


def link(dest, packages):
    roots, rows = selection(packages)

    def install(out):
        (out / "gem-packages").touch()
        work = out / ".wasmify"
        libs = []
        for name, root in roots.items():
            folder = work / "gems" / name
            folder.mkdir(parents=True)
            lib = root / "gems" / name / "lib"
            if lib.exists():
                (folder / "lib").symlink_to(lib)
            if name == "rbs":
                for resource in ("core", "stdlib", "schema"):
                    source = root / "gems" / name / resource
                    if source.is_dir():
                        (folder / resource).symlink_to(source)
            for notice in (root / "gems" / name).glob("*"):
                if notice.is_file():
                    shutil.copyfile(notice, folder / notice.name)
        for row in rows:
            name, version, _, ext, feature = row.split()
            root = roots[name]
            for notice in (root / "licenses" / f"{name}-{version}").glob("*"):
                shutil.copyfile(notice, work / "gems" / name / notice.name)
            archive = Path("gems", name, ext, Path(feature).name + ".a")
            paths = [archive]
            if name == "sqlite3":
                paths.append(Path("sql/libsqlite3.a"))
            for path in paths:
                (work / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / path, work / path)
                libs.append(f'".wasmify/{path}"\n')
        (work / "gem-libs").write_text("".join(libs))

    cache = sdk / ".wasmify/linked-gems"
    cache.mkdir(exist_ok=True)
    result = cache / cache_key(roots, rows)
    if not result.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = bundle.build(rows, Path(tmp), install=install)
            ready = Path(tmp) / "ready"
            ready.mkdir()
            for item in [
                "build",
                "ruby.wasm",
                "ruby-stdlib.zip",
                "extensions.lock",
                "licenses",
                "DISTRIBUTION.md",
            ]:
                (out / item).rename(ready / item)
            try:
                ready.rename(result)
            except OSError:
                if not result.is_dir():
                    raise
    dest.mkdir(exist_ok=True, parents=True)
    (dest / "current").symlink_to(result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["build", "link"])
    parser.add_argument("dest", type=Path)
    parser.add_argument("--lock", type=Path)
    parser.add_argument("--pins", type=Path)
    parser.add_argument("--resolve", action="store_true")
    parser.add_argument("--prelink", action="store_true")
    parser.add_argument("inputs", nargs="*")
    args = parser.parse_intermixed_args()
    dest = args.dest.resolve()
    if args.command == "build":
        package(dest, args.inputs, args.lock, args.pins, args.resolve)
        if args.prelink:
            with tempfile.TemporaryDirectory() as tmp:
                link(Path(tmp), [dest])
                shutil.copytree(Path(tmp) / "current", dest / "_linked")
    else:
        link(dest, [Path(s).resolve() for s in args.inputs])


if __name__ == "__main__":
    main()
