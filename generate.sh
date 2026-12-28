set -eu
export PATH="$PWD/.wasmify:$PATH"
rm -rf build/internal
WASM2GO_PURE=1 WASM2GO_STEP_BUDGET=1 buf generate --timeout 0
python3 tune_codegen.py
