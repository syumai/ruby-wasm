"""Replace the default native gems' Ruby files in an isolated SDK build."""

import sys
import zipfile
from pathlib import Path

sdk = Path(sys.argv[1])
root = Path(".wasmify/gems")
versions = {
    s[0]: s[1]
    for s in (line.split() for line in Path("extensions.lock").read_text().splitlines())
}
# The application supplies its other Ruby libraries through Bundler. Ensure
# the core files loaded before Bundler also match the new native components.
names = {"sqlite3", "msgpack", "bcrypt", "racc"} | (
    {"date", "bigdecimal", "json", "strscan", "stringio"} & versions.keys()
)
if Path("gem-packages").exists():
    names.update(versions)
with zipfile.ZipFile("ruby-stdlib.zip", "w") as z:

    def write(name, data):
        z.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED)

    with zipfile.ZipFile(sdk / "ruby-stdlib.zip") as orig:
        for name in orig.namelist():
            if name == "openssl.rb" and "bcrypt" not in versions:
                continue
            if name.split("/")[0].removesuffix(".rb") in names or name.startswith(
                "specifications/default/"
            ):
                continue
            write(name, orig.read(name))
    for name in sorted(names & versions.keys()):
        lib = root / name / "lib"
        for file in sorted(lib.rglob("*.rb")):
            write(str(file.relative_to(lib)), file.read_bytes())
        version = versions[name]
        spec = f"""Gem::Specification.new do |s|
  s.name = '{name}'
  s.version = '{version}'
  s.summary = 'Static WASI extension'
  s.require_paths = ['lib']
end
"""
        write(f"specifications/default/{name}-{version}.gemspec", spec.encode())

    # RBS looks for these alongside lib/ using __dir__.
    if "rbs" in versions:
        for folder in ("core", "stdlib", "schema"):
            for file in sorted((root / "rbs" / folder).rglob("*")):
                if file.is_file():
                    write(
                        "gem-data/" + str(file.relative_to(root / "rbs")),
                        file.read_bytes(),
                    )
