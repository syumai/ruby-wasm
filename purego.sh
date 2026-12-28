#!/bin/sh
# Run after make wasm. Reuse the CRuby core objects, omit every external gem.
set -eu
out=build/purego
mkdir -p "$out/.wasmify"
cp -R proto "$out/"
cp binding.cc binding.h buf.yaml buf.gen.yaml stdlib.py generate.sh tune_codegen.py link_reactor.sh "$out/"
for item in ruby-src bridge; do ln -sfn "$PWD/$item" "$out/$item"; done
for item in wasi-sdk binaryen-version_130 buf protoc-gen-wasmify-go ext reactor.o parser.o generator.o; do
    ln -sfn "$PWD/.wasmify/$item" "$out/.wasmify/$item"
done
cd "$out"
: > extensions.lock
: > lock-profile
: > .wasmify/gem-libs
python3 stdlib.py >.wasmify/stdlib.c
.wasmify/wasi-sdk/bin/clang -O2 -Iruby-src/include -Iruby-src/.ext/include/wasm32-wasi -Iruby-src -D_WASI_EMULATED_SIGNAL -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_PROCESS_CLOCKS -c .wasmify/stdlib.c -o .wasmify/stdlib.o
bash link_reactor.sh .wasmify/parser.o .wasmify/generator.o
bash generate.sh
