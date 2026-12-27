"""Register selected CRuby sources as lazy static features in the reactor."""

from pathlib import Path
import tarfile
import io


def library(name, root):
    path = name + ".rb"
    source = Path("ruby-src") / root / path
    if source.exists():
        return source.read_bytes()
    gem = next(Path("ruby-src/gems").glob(name + "-*.gem"))
    with tarfile.open(gem) as archive:
        data = archive.extractfile("data.tar.gz").read()
    with tarfile.open(fileobj=io.BytesIO(data)) as contents:
        return contents.extractfile("lib/" + path).read()


print("#include <ruby.h>")
print("extern void ruby_init_ext(const char *, void (*)(void));")
print("extern void Init_parser(void), Init_generator(void);")
features = [
    "json",
    "json/version",
    "json/common",
    "json/ext",
    "json/ext/generator/state",
    "ostruct",
    "prettyprint",
    "pp",
    "benchmark",
    "tsort",
    "shellwords",
    "forwardable",
    "delegate",
    "find",
]
for i, name in enumerate(features):
    root = "ext/json/lib" if name.startswith("json") else "lib"
    data = library(name, root)
    print(f"static void load_{i}(void) {{")
    print("static const char source[] = {")
    for start in range(0, len(data), 32):
        print(",".join(map(str, data[start : start + 32])) + ",")
    print("0};")
    print(
        'VALUE scope = rb_funcall(rb_const_get(rb_cObject, rb_intern("TOPLEVEL_BINDING")), rb_intern("dup"), 0);'
    )
    print(
        f'rb_funcall(scope, rb_intern("eval"), 2, rb_utf8_str_new_cstr(source), rb_str_new_cstr("{name}.rb")); }}'
    )
extensions = [
    "zlib",
    "ripper",
    "objspace",
    "etc",
    "psych",
    "bigdecimal",
    "stringio",
    "strscan",
    "date_core",
    "digest",
    "digest/md5",
    "digest/sha1",
    "digest/sha2",
]
print("void register_stdlib(void) {")
for enc in "utf_16be utf_16le utf_32be utf_32le iso_8859_1 windows_1252 euc_jp windows_31j shift_jis".split():
    print(f'extern void Init_{enc}(void); ruby_init_ext("enc/{enc}.so", Init_{enc});')
for (
    trans
) in "utf_16_32 single_byte japanese japanese_euc japanese_sjis iso2022".split():
    print(
        f'extern void Init_trans_{trans}(void); ruby_init_ext("enc/trans/{trans}.so", Init_trans_{trans});'
    )
for entry in Path("extensions.lock").read_text().splitlines():
    extensions.append(entry.split()[4])
for feature in extensions:
    init = "Init_" + feature.split("/")[-1]
    print(f'extern void {init}(void); ruby_init_ext("{feature}.so", {init});')
print('ruby_init_ext("json/ext/parser.so", Init_parser);')
print('ruby_init_ext("json/ext/generator.so", Init_generator);')
for i, name in enumerate(features):
    print(f'ruby_init_ext("{name}.so", load_{i});')
print("}")
