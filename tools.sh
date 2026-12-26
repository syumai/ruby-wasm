#!/usr/bin/env bash
set -eu
export GOBIN="$PWD/.wasmify"
mkdir -p "$GOBIN"
export PATH="$GOBIN:$PATH"
go install github.com/goccy/wasmify/cmd/wasmify@v0.8.0
if ! command -v buf >/dev/null; then
    curl -fsSL "https://github.com/bufbuild/buf/releases/download/v1.76.0/buf-$(uname -s)-$(uname -m)" -o "$GOBIN/buf"
    chmod +x "$GOBIN/buf"
fi
sdk="$GOBIN/wasi-sdk"
if [ ! -x "$sdk/bin/clang" ]; then
    wasmify install-sdk --path "$sdk"
fi
# wasi-sdk 31 for Apple Silicon links libedit via an absolute CI path.
if [ "$(uname -s)" = Darwin ]; then
    lib="$sdk/lib/libLLVM.dylib"
    old=$(otool -L "$lib" | awk '/\/Users\/.*libedit/{print $1}')
    if [ -n "$old" ]; then
        install_name_tool -change "$old" @loader_path/libedit.0.dylib "$lib"
        codesign -fs - "$lib"
    fi
fi
"$sdk/bin/clang" -dumpmachine
ln -sf llvm-ar "$sdk/bin/ar"
go install github.com/goccy/wasmify/protoc-plugins/protoc-gen-wasmify-go@v0.8.0
if [ ! -x "$GOBIN/binaryen-version_130/bin/wasm-opt" ]; then
    case "$(uname -s)" in
        Darwin) os=macos ;;
        Linux) os=linux ;;
        *) exit 1 ;;
    esac
    arch=$(uname -m)
    if [ "$arch" = aarch64 ]; then arch=arm64; fi
    curl -fSL --retry 3 "https://github.com/WebAssembly/binaryen/releases/download/version_130/binaryen-version_130-$arch-$os.tar.gz" -o "$GOBIN/binaryen.tar.gz"
    tar xzf "$GOBIN/binaryen.tar.gz" -C "$GOBIN"
fi
