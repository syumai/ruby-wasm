set -eu
sdk=$PWD/.wasmify/wasi-sdk
python3 stdlib.py >.wasmify/stdlib.c
compile() {
    "$sdk/bin/clang" -O2 -Iruby-src/include -Iruby-src/.ext/include/wasm32-wasi -Iruby-src -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_PROCESS_CLOCKS -c "$@"
}
compile reactor.c -o .wasmify/reactor.o
compile .wasmify/stdlib.c -o .wasmify/stdlib.o
compile -DJSON_GENERATOR ruby-src/ext/json/generator/generator.c -o .wasmify/generator.o
compile -DHAVE_RB_ENC_INTERNED_STR -DHAVE_RB_HASH_NEW_CAPA -DHAVE_RB_HASH_BULK_INSERT -DHAVE_RB_CATEGORY_WARN -DHAVE_STRNLEN ruby-src/ext/json/parser/parser.c -o .wasmify/parser.o
"$sdk/bin/clang++" -O2 -I. -mexec-model=reactor -fno-exceptions -Wl,-z,stack-size=16777216 -Wl,--max-memory=268435456 -Wl,--strip-all bridge/api_bridge.cc binding.cc .wasmify/reactor.o .wasmify/stdlib.o .wasmify/parser.o .wasmify/generator.o ruby-src/libruby-static.a -ldl -lcrypt -lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-getpid -lwasi-emulated-process-clocks -lc-printscan-long-double -o .wasmify/raw.wasm
.wasmify/binaryen-version_130/bin/wasm-opt .wasmify/raw.wasm --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext --enable-mutable-globals --enable-reference-types --asyncify -O2 -o ruby.wasm
