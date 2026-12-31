"""Register selected CRuby sources as lazy static features in the reactor."""

import io
import tarfile
from pathlib import Path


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


entries = [line.split() for line in Path("extensions.lock").read_text().splitlines()]
locked = {row[0]: row[1] for row in entries}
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
if (
    "json" in locked
    and not Path(".wasmify/gems/json/lib/json/ext/generator/state.rb").exists()
):
    features.remove("json/ext/generator/state")
for i, name in enumerate(features):
    root = "ext/json/lib" if name.startswith("json") else "lib"
    if name.startswith("json") and "json" in locked:
        data = Path(".wasmify/gems/json/lib", name + ".rb").read_bytes()
    else:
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
    "coverage",
    "rbconfig/sizeof",
    "etc",
    "cgi/escape",
    "psych",
    "bigdecimal",
    "dbm",
    "fcntl",
    "digest/bubblebabble",
    "io/nonblock",
    "stringio",
    "strscan",
    "date_core",
    "digest",
    "digest/md5",
    "digest/rmd160",
    "digest/sha1",
    "digest/sha2",
]
print("void register_stdlib(void) {")
for enc in [
    "utf_16be",
    "utf_16le",
    "utf_32be",
    "utf_32le",
    "iso_8859_1",
    "windows_1252",
    "euc_jp",
    "windows_31j",
    "shift_jis",
    "big5",
    "cesu_8",
    "cp949",
    "emacs_mule",
    "euc_kr",
    "euc_tw",
    "gb18030",
    "gb2312",
    "gbk",
    "iso_8859_2",
    "iso_8859_3",
    "iso_8859_4",
    "iso_8859_5",
    "iso_8859_6",
    "iso_8859_7",
    "iso_8859_8",
    "iso_8859_9",
    "iso_8859_10",
    "iso_8859_11",
    "iso_8859_13",
    "iso_8859_14",
    "iso_8859_15",
    "iso_8859_16",
    "koi8_r",
    "koi8_u",
    "windows_1250",
    "windows_1251",
    "windows_1253",
    "windows_1254",
    "windows_1257",
]:
    print(f'extern void Init_{enc}(void); ruby_init_ext("enc/{enc}.so", Init_{enc});')
for trans in [
    "escape",
    "utf_16_32",
    "single_byte",
    "japanese",
    "japanese_euc",
    "japanese_sjis",
    "iso2022",
    "big5",
    "cesu_8",
    "chinese",
    "gb18030",
    "gbk",
    "korean",
]:
    print(
        f'extern void Init_trans_{trans}(void); ruby_init_ext("enc/trans/{trans}.so", Init_trans_{trans});'
    )
if Path("lock-profile").exists() or locked:
    print("VALUE versions = rb_hash_new();")
    for name, version in locked.items():
        print(
            f'rb_hash_aset(versions, rb_str_new_cstr("{name}"), rb_obj_freeze(rb_str_new_cstr("{version}")));'
        )
    print('rb_define_global_const("GRUBY_NATIVE_GEMS", rb_obj_freeze(versions));')
for _, _, _, _, feature in entries:
    if feature not in extensions and feature not in (
        "json/ext/parser",
        "json/ext/generator",
    ):
        extensions.append(feature)
for feature in extensions:
    init = "Init_" + feature.split("/")[-1]
    if feature == "prism/prism":
        init = "locked_Init_prism"
    print(f'extern void {init}(void); ruby_init_ext("{feature}.so", {init});')
print('ruby_init_ext("json/ext/parser.so", Init_parser);')
print('ruby_init_ext("json/ext/generator.so", Init_generator);')
for i, name in enumerate(features):
    print(f'ruby_init_ext("{name}.so", load_{i});')
print("}")
