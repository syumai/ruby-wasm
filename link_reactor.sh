set -eu
sdk=$PWD/.wasmify/wasi-sdk
# Clang may run a second, implicit wasm-opt when Binaryen is on PATH.
# Asyncify must see the linked module before any such optimization.
"$sdk/bin/clang++" --no-wasm-opt -O2 -I. -mexec-model=reactor -fno-exceptions -Wl,--wrap=stat,--wrap=lstat,--wrap=fstat,--wrap=fstatat -Wl,-z,stack-size=25165824 -Wl,--max-memory=1073741824 bridge/api_bridge.cc binding.cc .wasmify/reactor.o .wasmify/wasi_dup.o .wasmify/stdlib.o "$@" .wasmify/ext/*.o @.wasmify/gem-libs ruby-src/libruby-static.a -ldl -lcrypt -lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-getpid -lwasi-emulated-process-clocks -lc-printscan-long-double -o .wasmify/raw.wasm
.wasmify/binaryen-version_130/bin/wasm-opt .wasmify/raw.wasm --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext --enable-mutable-globals --enable-reference-types --asyncify -g -O2 -o .wasmify/optimized.wasm
# Keep symbol names available to Asyncify until the final strip.
"$sdk/bin/llvm-strip" --strip-all .wasmify/optimized.wasm -o ruby.wasm
