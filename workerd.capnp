using Workerd = import "/workerd/workerd.capnp";
const config :Workerd.Config = (
  services = [(name = "ruby", worker = (
    compatibilityDate = "2026-01-01",
    modules = [
      (name = "examples/worker.mjs", esModule = embed ".wasmify/worker.mjs"),
      (name = "ruby-worker.wasm", wasm = embed "ruby-worker.wasm")
    ]
  ))]
);
