set -eu
mkdir -p .wasmify
npx --yes esbuild@0.28.2 examples/worker.mjs --bundle --format=esm '--external:*.wasm' --outfile=.wasmify/worker.mjs
workerd test workerd.capnp
