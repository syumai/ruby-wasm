set -eu
export WASI_SDK_PATH="$PWD/.wasmify/wasi-sdk"
export PATH="$PWD/.wasmify:$PATH"
# Keep Wasmify's generated workflows and phase metadata in a scratch tree.
root=$PWD
work=$(mktemp -d "$root/.wasmify/bridge.XXXXXX")
cp binding.h binding.cc wasmify.json buf*.yaml "$work/"
cd "$work"
ln -s "$root/ruby-src" ruby-src
wasmify parse-headers --header binding.h --clang "$WASI_SDK_PATH/bin/clang++"
wasmify gen-proto
cp -R bridge proto "$root/"
