"""Package pure Ruby libraries from the matching CRuby source checkout."""

from pathlib import Path
import os
import re
import zipfile
import sys

src = Path(sys.argv[1])
with zipfile.ZipFile("ruby-stdlib.zip", "w") as z:
    gemlibs = [
        "../.wasmify/gems/" + line.split()[0] + "/lib"
        for line in Path("extensions.lock").read_text().splitlines()
    ]
    for root in gemlibs + [
        "lib",
        "ext/date/lib",
        "ext/digest/lib",
        "ext/digest/sha2/lib",
        "ext/strscan/lib",
        "ext/ripper/lib",
        "ext/objspace/lib",
        "ext/psych/lib",
        "../.wasmify/decimal/lib",
    ]:
        for file in sorted((src / root).rglob("*.rb")):
            name = file.relative_to(src / root)
            # mkmf installs the SHA2 wrapper under its digest target prefix.
            if root == "ext/digest/sha2/lib":
                name = Path("digest") / name
            if (
                name.parts[0].split(".")[0]
                in "rdoc irb prism reline mkmf ruby_vm".split()
            ):
                continue
            z.writestr(
                zipfile.ZipInfo(str(name)), file.read_bytes(), zipfile.ZIP_DEFLATED
            )

    # Bundler resolves its own executable and gemspec relative to the
    # library directory when running from a CRuby source distribution.
    for file, name in [
        ("libexec/bundle", "gem-data/libexec/bundle"),
        ("lib/bundler/bundler.gemspec", "bundler/bundler.gemspec"),
    ]:
        z.writestr(zipfile.ZipInfo(name), (src / file).read_bytes(), zipfile.ZIP_DEFLATED)

    if any(line.startswith("bcrypt ") for line in Path("extensions.lock").read_text().splitlines()):
        z.writestr(zipfile.ZipInfo("openssl.rb"), Path("openssl_random.rb").read_bytes(), zipfile.ZIP_DEFLATED)

    config = (src / "rbconfig.rb").read_text()
    # The cross compiler and build Ruby can live outside the source tree.
    config = re.sub(r"--with-baseruby=[^']+", "--with-baseruby=ruby", config)
    if sdk := os.environ.get("GRUBY_WASI_SDK"):
        config = config.replace(sdk, "/opt/wasi-sdk")
        config = config.replace(str(Path(sdk).resolve()), "/opt/wasi-sdk")
    config = config.replace(
        str(src.resolve().parent / ".wasmify" / "wasi-sdk"), "/opt/wasi-sdk"
    )
    config = config.replace(str(src.resolve()), "/ruby-src")
    config = config.replace(str(src.resolve().parent), "/build")
    z.writestr(zipfile.ZipInfo("wasm32-wasi/rbconfig.rb"), config, zipfile.ZIP_DEFLATED)
    # Static C-only extensions have no Ruby loader in lib/.
    specs = [
        ("dbm", "1.1.0", ["lib/dbm.so"]),
        ("fcntl", "1.3.0", ["lib/fcntl.so"]),
        ("io-nonblock", "0.3.2", ["lib/io/nonblock.so"]),
    ]
    for entry in Path("extensions.lock").read_text().splitlines():
        name, version, _, _, feature = entry.split()
        specs.append((name, version, [f"lib/{name}.rb", f"lib/{feature}.so"]))
    for name, version, files in specs:
        spec = f"""Gem::Specification.new do |s|
  s.name = '{name}'
  s.version = '{version}'
  s.summary = '{name} statically linked for wasm32-wasi'
  s.files = {files!r}
  s.require_paths = ['lib']
end
"""
        z.writestr(
            zipfile.ZipInfo(f"specifications/default/{name}-{version}.gemspec"),
            spec,
            zipfile.ZIP_DEFLATED,
        )
    z.writestr(zipfile.ZipInfo("wasi/jobs.rb"), Path("wasi_jobs.rb").read_bytes(), zipfile.ZIP_DEFLATED)
    z.writestr(zipfile.ZipInfo("wasi/active_job.rb"), Path("wasi_active_job.rb").read_bytes(), zipfile.ZIP_DEFLATED)
