set -eu
sdk=$PWD/.wasmify/wasi-sdk
python3 stdlib.py >.wasmify/stdlib.c
compile() {
    "$sdk/bin/clang" -O2 -Iruby-src/include -Iruby-src/.ext/include/wasm32-wasi -Iruby-src -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_PROCESS_CLOCKS -c "$@"
}
compile reactor.c -o .wasmify/reactor.o
compile .wasmify/stdlib.c -o .wasmify/stdlib.o
compile -DHAVE_RUBY_XFREE_SIZED -DJSON_GENERATOR ruby-src/ext/json/generator/generator.c -o .wasmify/generator.o
compile -DHAVE_RUBY_XFREE_SIZED -DHAVE_RB_STR_TO_INTERNED_STR -DHAVE_RB_ENC_INTERNED_STR -DHAVE_RB_HASH_NEW_CAPA -DHAVE_RB_HASH_BULK_INSERT -DHAVE_RB_CATEGORY_WARN -DHAVE_STRNLEN ruby-src/ext/json/parser/parser.c -o .wasmify/parser.o
mkdir -p .wasmify/ext
for src in stringio/stringio strscan/strscan date/date_core date/date_parse date/date_strftime date/date_strptime digest/digest digest/md5/md5 digest/md5/md5init digest/sha1/sha1 digest/sha1/sha1init digest/sha2/sha2 digest/sha2/sha2init; do
    compile -DHAVE_TYPE_RB_IO_MODE_T -DHAVE_RB_GC_LOCATION -DHAVE_RB_INT_PARSE_CSTR -DHAVE_RB_CATEGORY_WARN -DHAVE_RB_REG_ONIG_MATCH -DHAVE_ONIG_REGION_MEMSIZE "ruby-src/ext/$src.c" -o ".wasmify/ext/${src##*/}.o"
done
. ./extensions.sh
"$sdk/bin/clang++" -O2 -I. -mexec-model=reactor -fno-exceptions -Wl,-z,stack-size=16777216 -Wl,--max-memory=268435456 -Wl,--strip-all bridge/api_bridge.cc binding.cc .wasmify/reactor.o .wasmify/stdlib.o .wasmify/parser.o .wasmify/generator.o .wasmify/ext/*.o @.wasmify/gem-libs ruby-src/libruby-static.a -ldl -lcrypt -lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-getpid -lwasi-emulated-process-clocks -lc-printscan-long-double -o .wasmify/raw.wasm
.wasmify/binaryen-version_130/bin/wasm-opt .wasmify/raw.wasm --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext --enable-mutable-globals --enable-reference-types --asyncify -O2 -o ruby.wasm
