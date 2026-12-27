set -eu
export WASI_SDK_PATH="$PWD/.wasmify/wasi-sdk"
export PATH="$PWD/.wasmify/binaryen-version_130/bin:$PATH"
cd ruby-src
./configure --host=wasm32-unknown-wasi --build="$(tool/config.guess)" --with-baseruby="$(command -v ruby)" --disable-install-doc --disable-yjit --disable-rjit --without-gmp --disable-rubygems --with-static-linked-ext --with-ext= --disable-shared optflags=-O2 debugflags=-g0
make no_git=no yes_git=no -j10 libruby-static.a
make no_git=no yes_git=no encdb.h transdb.h
