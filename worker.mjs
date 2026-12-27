import { executionLimits, managedSandbox } from "@sandbox-engines/core/sandbox";
import { createWasi, budget } from "@sandbox-engines/core/wasi";
import { createSession } from "./ruby.mjs";

export function instantiate(module, archive = null, options = {}) {
  if (
    !WebAssembly.Module.imports(module).some(
      (i) => i.module === "sandbox" && i.name === "tick",
    )
  )
    throw new Error("Use the metered ruby-worker.wasm");
  const limits = executionLimits(10_000_000, options.limits);
  const meter = budget(100_000_000);
  const host = createWasi(module, archive, meter, options.env, null, {
    mounts: options.mounts,
    outputBytes: limits.outputBytes,
    outputChunks: limits.outputChunks,
  });
  // The read-only /stdlib ZIP has no symlinks. CRuby realpath expects
  // EINVAL for a non-link. The WASI shim returns ENOTSUP for readlink.
  const wasi = host.imports.wasi_snapshot_preview1;
  const readlink = wasi.path_readlink;
  wasi.path_readlink = (fd, ...args) => {
    const rc = readlink(fd, ...args);
    return archive && fd === 3 && rc === 58 ? 28 : rc;
  };
  const instance = new WebAssembly.Instance(module, host.imports);
  host.wasi.initialize(instance);
  const session = createSession(instance, limits.interpreterResponseBytes);
  if (archive) {
    const setup = session.eval(
      '$LOAD_PATH.unshift("/stdlib", "/stdlib/wasm32-wasi"); nil',
    );
    if (!setup.ok) throw new Error(setup.error);
  }
  if (options.cwd !== undefined) {
    if (!options.cwd.startsWith("/") || options.cwd.includes("\0"))
      throw new Error("Invalid cwd");
    const path = Array.from(new TextEncoder().encode(options.cwd)).join(",");
    const result = session.eval("Dir.chdir([" + path + "].pack('C*'))");
    if (!result.ok) throw new Error(result.error);
  }
  return managedSandbox(true, limits, (code) => {
    meter.reset(limits.fuel);
    host.resetLogs();
    const result = session.eval(code);
    if (result.ok) return { ...result, ...host.output };
    return {
      ok: false,
      ...host.output,
      error: {
        name: result.exit === undefined ? "RubyError" : "SystemExit",
        message: result.error ?? "exit " + result.exit,
      },
    };
  });
}
