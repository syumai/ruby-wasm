set -eu
sdk=$PWD/.wasmify/wasi-sdk
python3 stdlib.py >.wasmify/stdlib.c
compile() {
    "$sdk/bin/clang" -O2 -Iruby-src/include -Iruby-src/.ext/include/wasm32-wasi -Iruby-src -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_PROCESS_CLOCKS -c "$@"
}
ruby -Iruby-src/enc/trans ruby-src/tool/transcode-tblgen.rb --force --output=.wasmify/windows_1258.c windows_1258.trans
mkdir -p .wasmify/ext
compile .wasmify/windows_1258.c -o .wasmify/ext/windows_1258.o
compile reactor.c -o .wasmify/reactor.o
compile wasi_dup.c -o .wasmify/wasi_dup.o
compile .wasmify/stdlib.c -o .wasmify/stdlib.o
compile -DHAVE_RUBY_XFREE_SIZED -DJSON_GENERATOR ruby-src/ext/json/generator/generator.c -o .wasmify/generator.o
compile -DHAVE_RUBY_XFREE_SIZED -DHAVE_RB_STR_TO_INTERNED_STR -DHAVE_RB_ENC_INTERNED_STR -DHAVE_RB_HASH_NEW_CAPA -DHAVE_RB_HASH_BULK_INSERT -DHAVE_RB_CATEGORY_WARN -DHAVE_STRNLEN ruby-src/ext/json/parser/parser.c -o .wasmify/parser.o
for src in fcntl/fcntl coverage/coverage rbconfig/sizeof/sizes rbconfig/sizeof/limits stringio/stringio strscan/strscan date/date_core date/date_parse date/date_strftime date/date_strptime digest/digest digest/md5/md5 digest/md5/md5init digest/rmd160/rmd160 digest/rmd160/rmd160init digest/sha1/sha1 digest/sha1/sha1init digest/sha2/sha2 digest/sha2/sha2init; do
    compile -DHAVE_TYPE_RB_IO_MODE_T -DHAVE_RB_GC_LOCATION -DHAVE_RB_INT_PARSE_CSTR -DHAVE_RB_CATEGORY_WARN -DHAVE_RB_REG_ONIG_MATCH -DHAVE_ONIG_REGION_MEMSIZE "ruby-src/ext/$src.c" -o ".wasmify/ext/${src##*/}.o"
done
compile -DHAVE_RB_IO_DESCRIPTOR ruby-src/ext/io/nonblock/nonblock.c -o .wasmify/ext/nonblock.o
compile -DHAVE_RB_LEN_T ruby-src/ext/digest/bubblebabble/bubblebabble.c -o .wasmify/ext/bubblebabble.o
. ./extensions.sh
bash link_reactor.sh .wasmify/parser.o .wasmify/generator.o
