"""Cross-build locked gems with their own extconf.rb and CRuby's target config."""

import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

from git_gems import BCRYPT_REVISION, BCRYPT_SHA

root = Path(__file__).resolve().parent
work = root / ".wasmify"
sdk = work / "wasi-sdk/bin"
src = root / "ruby-src"
fake = src / "wasm32-wasi-fake.rb"
ruby = os.environ.get("GRUBY_BASERUBY", "ruby")
libs = []
gems = work / "gems"
gems.mkdir(exist_ok=True)
if not fake.exists():
    raise SystemExit("Build the CRuby SDK first with make wasm")
seen = {}
for line in (root / "extensions.lock").read_text().splitlines():
    name, version, digest, ext, feature = line.split()
    if not re.fullmatch(r"[\w-]+", name) or not re.fullmatch(r"[\w.-]+", version):
        raise ValueError(name)
    if not re.fullmatch(r"(?:[\w-]+/)*\w+", feature) or not re.fullmatch(
        r"[\w-]+(?:/[\w-]+)*", ext
    ):
        raise ValueError(line)
    file = gems / f"{name}-{version}.gem"
    git = name == "bcrypt" and version == "3.1.22" and digest == BCRYPT_SHA
    url = "https://rubygems.org/downloads/" + file.name
    if git:
        file = gems / f"bcrypt-{BCRYPT_REVISION}.tar.gz"
        url = f"https://codeload.github.com/bcrypt-ruby/bcrypt-ruby/tar.gz/{BCRYPT_REVISION}"
    if not file.exists():
        with urllib.request.urlopen(url, timeout=90) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(file)
        file.write_bytes(data)
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError(file)
    target = gems / name
    if name in seen:
        if seen[name] != (version, digest):
            raise ValueError(f"conflicting builds for {name}")
    else:
        seen[name] = (version, digest)
        if target.exists():
            shutil.rmtree(target)
        if git:
            with tarfile.open(file) as archive:
                archive.extractall(gems, filter="data")
            (gems / f"bcrypt-ruby-{BCRYPT_REVISION}").rename(target)
        else:
            with tarfile.open(file) as gem:
                data = gem.extractfile("data.tar.gz").read()
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(target, filter="data")
    directory = target / ext
    options = []
    extra = []
    env = os.environ.copy()
    env.pop("CC", None)
    env.pop("PKG_CONFIG_PATH", None)
    env["PKG_CONFIG_LIBDIR"] = str(work / "sql")
    if name == "puma":
        env["PUMA_DISABLE_SSL"] = "1"
    if name == "sqlite3":
        sql = work / "sql"
        sql.mkdir(exist_ok=True)
        [autoconf] = (target / "ports/archives").glob("sqlite-autoconf-*.tar.gz")
        with tarfile.open(autoconf) as archive:
            for filename in ["sqlite3.c", "sqlite3.h"]:
                [member] = [m for m in archive if m.name.endswith("/" + filename)]
                (sql / filename).write_bytes(archive.extractfile(member).read())
        subprocess.run(
            [
                sdk / "clang",
                "-O2",
                "-DSQLITE_THREADSAFE=0",
                "-DSQLITE_TEMP_STORE=3",
                "-DSQLITE_OMIT_LOAD_EXTENSION",
                "-DSQLITE_ENABLE_COLUMN_METADATA",
                "-DSQLITE_ENABLE_FTS5",
                "-DSQLITE_EXTRA_INIT=gruby_sqlite_init",
                "-D_WASI_EMULATED_MMAN",
                "-D_WASI_EMULATED_GETPID",
                "-c",
                "sqlite3.c",
                "-o",
                "sqlite3.o",
            ],
            cwd=sql,
            check=True,
        )
        subprocess.run(
            [sdk / "clang", "-O2", "-I.", "-c", root / "wasi_sqlite.c", "-o", "guest.o"],
            cwd=sql,
            check=True,
        )
        subprocess.run(
            [sdk / "llvm-ar", "rcs", "libsqlite3.a", "sqlite3.o", "guest.o"],
            cwd=sql,
            check=True,
        )
        options = [
            "--enable-system-libraries",
            f"--with-opt-include={sql}",
            f"--with-opt-lib={sql}",
        ]
        extra.append(sql / "libsqlite3.a")
    subprocess.run(
        [
            ruby,
            "--disable=gems",
            "-ryaml",
            "-e",
            '$static=true; require ARGV.shift; load "extconf.rb"',
            fake,
            *options,
        ],
        cwd=directory,
        env=env,
        check=True,
    )
    make = ["make", "-j4", "static"]
    if name == "bootsnap":
        make.append(f"cppflags=-include {root / 'wasi_mkstemp.h'}")
    subprocess.run(make, cwd=directory, env=env, check=True)
    static = directory / (Path(feature).name + ".a")
    if not static.exists():
        raise ValueError(f"{static} missing, check extension feature name")
    if name == "prism":
        # CRuby embeds its own Prism. Isolate the gem's parser symbols.
        nm = subprocess.check_output([sdk / "llvm-nm", static], text=True)
        symbols = sorted(set(re.findall(r"^\w+ [TDB] (\w+)$", nm, re.MULTILINE)))
        if not symbols:
            raise ValueError("no Prism symbols")
        header = directory / "locked.h"
        header.write_text("".join(f"#define {s} locked_{s}\n" for s in symbols))
        subprocess.run(["make", "clean"], cwd=directory, env=env, check=True)
        subprocess.run(
            [*make, f"cppflags=-include {header}"], cwd=directory, env=env, check=True
        )
    libs.extend([static, *extra])
(work / "gem-libs").write_text("".join(f'"{lib.relative_to(root)}"\n' for lib in libs))
