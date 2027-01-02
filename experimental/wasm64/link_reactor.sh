set -eu
sdk=$PWD/.wasmify/wasi-sdk
# A separate build can support LP64 clients with buffers larger than INT_MAX.
case ${GRUBY_WASM64_MEMORY_GIB:-1} in
    1) max_memory=1073741824 ;;
    3) max_memory=3221225472 ;;
    *) echo "GRUBY_WASM64_MEMORY_GIB must be 1 or 3" >&2; exit 1 ;;
esac
# Clang may run a second, implicit wasm-opt when Binaryen is on PATH.
# Asyncify must see the linked module before any such optimization.
./cc --no-wasm-opt -O2 -I. -mexec-model=reactor -fno-exceptions -Wl,--wrap=dup,--wrap=dup2,--wrap=stat,--wrap=lstat,--wrap=fstat,--wrap=fstatat -Wl,-z,stack-size=50331648 -Wl,--max-memory="$max_memory" bridge/*.o .wasmify/reactor.o .wasmify/wasi_dup.o .wasmify/stdlib.o "$@" .wasmify/ext/*.o @.wasmify/gem-libs ruby-src/libruby-static.a -ldl -lcrypt -lwasi-emulated-mman -lwasi-emulated-signal -lwasi-emulated-getpid -lwasi-emulated-process-clocks -lc-printscan-long-double -o .wasmify/raw.wasm
wasm-opt .wasmify/raw.wasm --enable-memory64 --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext --enable-mutable-globals --enable-reference-types --asyncify -g -O2 -o .wasmify/optimized.wasm
# Keep symbol names available to Asyncify until the final strip.
llvm-strip --strip-all .wasmify/optimized.wasm -o ruby.wasm
