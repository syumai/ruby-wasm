#!/bin/sh
# Package the standard reactor and Worker adapter from the repository root.
set -eu
python3 notices.py --strict >/dev/null
mkdir -p build
tar -czf build/ruby-wasm.tar.gz README.md LICENSE LICENSE-RUBY LICENSE-BSDL \
    LICENSE.wasmify DISTRIBUTION.md licenses extensions.lock \
    ruby.wasm ruby-worker.wasm ruby-stdlib.zip ruby.mjs worker.mjs package.json
echo build/ruby-wasm.tar.gz
